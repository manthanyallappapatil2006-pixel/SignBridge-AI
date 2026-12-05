
from pathlib import Path
import math

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent

RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
MODEL_DIR = PROJECT_ROOT / "models"

# Protocol configuration
PROTOCOL_VERSION = "1.0"

# Sampling configuration
SAMPLING_RATE_HZ = 50
SAMPLE_INTERVAL_MS = 20

WINDOW_DURATION_SECONDS = 2
WINDOW_SIZE = SAMPLING_RATE_HZ * WINDOW_DURATION_SECONDS
WINDOW_OVERLAP = 0

# Flex sensor configuration
FLEX_CHANNELS = [
    "thumb",
    "index",
    "middle",
    "ring",
    "little",
]

FLEX_CHANNEL_COUNT = len(FLEX_CHANNELS)

# MPU6050 channel configuration
ACCEL_CHANNELS = ["ax", "ay", "az"]
GYRO_CHANNELS = ["gx", "gy", "gz"]

IMU_CHANNELS = ACCEL_CHANNELS + GYRO_CHANNELS

# MPU6050 fixed ranges
ACCEL_RANGE_G = 2
GYRO_RANGE_DPS = 250

ACCEL_SENSITIVITY = 16384  # LSB/g
GYRO_SENSITIVITY = 131     # LSB/(degree/second)

GRAVITY = 9.80665
DEG_TO_RAD = math.pi / 180

# Serial communication
SERIAL_BAUD_RATE = 115200
# ESP32 ADC configuration
ADC_RESOLUTION_BITS = 12
ADC_MAX_COUNT = (2 ** ADC_RESOLUTION_BITS) - 1

# Finalize after checking actual ESP32 board and sensor wiring
ADC_ATTENUATION = "not_configured"

# Feature extraction
FEATURES = [
    "mean",
    "std",
    "min",
    "max",
    "range",
    "slope",
]

# Gesture labels
# Replace these placeholders with verified ISL gesture labels.
DEFAULT_LABELS = [
    "idle",
    "other",
]

# Model configuration
RANDOM_STATE = 42
TEST_SIZE = 0.2

# Prediction configuration
CONFIDENCE_THRESHOLD = 0.70