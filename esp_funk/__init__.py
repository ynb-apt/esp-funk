"""ESP-Funk: desktop receiver for ESP32 boards running the ESP-SDR firmware."""
import os

__version__ = "1.0.0"

# The matrices here are small: several BLAS threads would gain nothing and only burn power.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
