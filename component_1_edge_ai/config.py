import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from the local .env file
load_dotenv()

# Define core project directory paths
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"
STATIC_DIR = BASE_DIR / "static"
EVIDENCE_DIR = STATIC_DIR / "evidence"

# Create runtime data, models, and evidence folders if missing
DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

# Toggle between simulated workstation mode and physical Raspberry Pi hardware
MOCK_HARDWARE = False

# Set local SQLite database path
DATABASE_PATH = DATA_DIR / "dengue_edge.db"

# Define sensor polling and vision inference intervals in seconds
DHT_READ_INTERVAL = 30.0
GPS_READ_INTERVAL = 5.0
CAMERA_CAPTURE_INTERVAL = 600.0  # 10 minutes

# Set Kaduwela MOH baseline coordinates as fallback GPS values
DEFAULT_LATITUDE = 6.9271
DEFAULT_LONGITUDE = 79.9612

# Configure OpenWeatherMap API credentials and endpoint
WEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "")
WEATHER_API_URL = "https://api.openweathermap.org/data/2.5/weather"

# Configure MongoDB Atlas connection URI and target database name
MONGODB_URI = os.getenv("MONGODB_URI", "")
MONGODB_DB_NAME = os.getenv("MONGODB_DB_NAME", "dengue_guardian_db")
