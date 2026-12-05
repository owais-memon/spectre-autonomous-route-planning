import os

# Map Configuration
DEFAULT_LOCATION = "San Francisco, California, USA"
DEFAULT_DIST = 2000  # meters
NETWORK_TYPE = "drive"  # or 'walk', 'bike', 'all'

# Risk Weights (Default)
WEIGHT_DISTANCE = 1.0
WEIGHT_POPULATION = 5.0
WEIGHT_OBSTACLE = 10.0
WEIGHT_ENERGY = 2.0

# Paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
CACHE_DIR = os.path.join(DATA_DIR, "cache")

os.makedirs(CACHE_DIR, exist_ok=True)
