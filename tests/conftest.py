import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVICE_DIR = os.path.join(ROOT, "services", "file-intake")
if SERVICE_DIR not in sys.path:
    sys.path.insert(0, SERVICE_DIR)
