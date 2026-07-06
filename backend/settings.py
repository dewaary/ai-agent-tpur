# Step 1: Konfigurasi terpusat.
# Memuat config.json (daftar villa, workflow ID, URL OTA) dan API key dari env.

import json
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(BASE_DIR, "config.json"), encoding="utf-8") as f:
    CONFIG = json.load(f)

API_KEY = os.getenv("BROWSERACT_API_KEY", "")
API_BASE = CONFIG["browseract"]["api_base"]

VILLAS = CONFIG["villas"]
OTAS = CONFIG["otas"]
DEFAULTS = CONFIG["defaults"]
BROWSERACT = CONFIG["browseract"]


def workflow_id_for(ota_key: str):
    """Workflow ID per-OTA jika ada, jika tidak pakai default."""
    return BROWSERACT["workflow_ids"].get(ota_key) or BROWSERACT["workflow_id_default"]
