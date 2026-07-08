# Step 1: Konfigurasi terpusat.
# Memuat config.json (daftar villa, actor Apify, URL OTA).
# API token dibaca dari env APIFY_TOKEN (lihat apify_api.py).

import json
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(BASE_DIR, "config.json"), encoding="utf-8") as f:
    CONFIG = json.load(f)

VILLAS = CONFIG["villas"]
OTAS = CONFIG["otas"]
DEFAULTS = CONFIG["defaults"]
