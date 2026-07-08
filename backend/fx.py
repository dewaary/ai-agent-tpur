# Step 10: Konversi kurs.
# Dipakai saat provider mengembalikan mata uang berbeda dari tampilan
# (mis. actor Airbnb selalu USD, tampilan bot IDR).
# Kurs diambil dari open.er-api.com (gratis, tanpa API key), di-cache 12 jam.
# Jika API gagal, memakai kurs cadangan dari config ("fx_fallback").

import time

import requests

from settings import CONFIG

_cache = {}  # target -> {"rate": float, "ts": epoch}
_TTL = 12 * 3600


def usd_to(target: str):
    """Kurs USD -> target (mis. 'IDR'). None jika tidak tersedia.
    Jika config "fx_mode" = "fixed", selalu pakai kurs standar dari
    "fx_fallback" (tanpa API)."""
    target = target.upper()
    if target == "USD":
        return 1.0
    if CONFIG.get("fx_mode") == "fixed":
        return CONFIG.get("fx_fallback", {}).get(target)
    hit = _cache.get(target)
    if hit and time.time() - hit["ts"] < _TTL:
        return hit["rate"]
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=15)
        rate = float(r.json()["rates"][target])
        _cache[target] = {"rate": rate, "ts": time.time()}
        return rate
    except Exception:
        return CONFIG.get("fx_fallback", {}).get(target)
