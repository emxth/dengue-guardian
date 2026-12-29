import torch
import torch.nn.functional as F
from torch.nn import Dropout, LSTM, Linear, Parameter
from torch_geometric.nn import GCNConv


class AdaptiveSTGNN(torch.nn.Module):
    def __init__(self, num_node_features, hidden_size=32, dropout_p=0.2):
        super().__init__()
        self.hidden_size = hidden_size

        # Blend factor between static graph topology (1 - alpha) and climate similarity (alpha)
        self.alpha = Parameter(torch.tensor(0.35))

        # 1. Spatial Layer: Learns spillover across neighboring MOH wards
        self.gcn = GCNConv(num_node_features, hidden_size)

        # 2. Temporal Layer: Learns weather -> vector -> case lags
        self.lstm = LSTM(hidden_size, hidden_size, batch_first=True)

        # 3. MC Dropout + Output Layer: 1-week, 2-week, and 4-week horizons
        self.dropout = Dropout(p=dropout_p)
        self.linear = Linear(hidden_size, 3)

    def compute_dynamic_edge_weight(self, x_t, edge_index):
        """
        Custom novelty: Climate-Weighted Dynamic Adjacency.
        Weights existing ward edges by rainfall & temperature similarity at step t.
        """
        src, dst = edge_index[0], edge_index[1]
        temp = x_t[:, 1]
        rain = x_t[:, 2]

        temp_diff = torch.abs(temp[src] - temp[dst])
        rain_diff = torch.abs(rain[src] - rain[dst])
        climate_sim = torch.exp(-(0.5 * temp_diff + 0.5 * rain_diff))

        blend = torch.sigmoid(self.alpha)
        edge_weight = (1.0 - blend) * torch.ones_like(climate_sim) + blend * climate_sim
        return edge_weight

    def forward(self, x_seq, edge_index):
        # x_seq shape: (Sequence_Length, Num_Wards, Num_Features)
        seq_len = x_seq.size(0)

        gcn_outputs = []
        for t in range(seq_len):
            edge_weight = self.compute_dynamic_edge_weight(x_seq[t], edge_index)
            x_t = self.gcn(x_seq[t], edge_index, edge_weight=edge_weight)
            x_t = F.relu(x_t)
            gcn_outputs.append(x_t)

        gcn_seq = torch.stack(gcn_outputs)
        lstm_in = gcn_seq.permute(1, 0, 2)
        lstm_out, _ = self.lstm(lstm_in)

        last_state = self.dropout(lstm_out[:, -1, :])
        out = self.linear(last_state)
        return F.relu(out)

    def predict_with_uncertainty(self, x, edge_index, n_iter=50):
        """
        Executes Monte Carlo Dropout for Uncertainty Quantification.
        """
        self.eval()
        for m in self.modules():
            if isinstance(m, Dropout):
                m.train()

        preds = []
        with torch.no_grad():
            for _ in range(n_iter):
                preds.append(self(x, edge_index).unsqueeze(0))

        preds_tensor = torch.cat(preds, dim=0)
        return preds_tensor.mean(dim=0), preds_tensor.std(dim=0)
