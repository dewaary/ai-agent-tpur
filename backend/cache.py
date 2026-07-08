# Step 7: Cache harga (SQLite, on-demand).
# Hasil scrape disimpan per (ota, listing, checkin, checkout).
# Pertanyaan yang sama dijawab instan selama data lebih muda dari ttl_days.
# Tulis "refresh" di pesan chat untuk memaksa scrape ulang.

import os
import sqlite3
import threading
from datetime import datetime

from settings import BASE_DIR, CONFIG

_CACHE_CFG = CONFIG.get("cache", {})
DB_PATH = os.path.join(BASE_DIR, _CACHE_CFG.get("db_file", "price_cache.db"))
TTL_DAYS = _CACHE_CFG.get("ttl_days", 7)

_lock = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    ota             TEXT NOT NULL,
    listing         TEXT NOT NULL,
    checkin         TEXT NOT NULL,
    checkout        TEXT NOT NULL,
    url             TEXT,
    currency        TEXT,
    price_per_night REAL,
    price_total     REAL,
    available       TEXT,
    notes           TEXT,
    scraped_at      TEXT NOT NULL,
    PRIMARY KEY (ota, listing, checkin, checkout)
)
"""


def _conn():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute(_SCHEMA)
    return con


def get(ota, listing, checkin, checkout):
    """Ambil baris cache yang masih segar (< ttl_days), atau None."""
    with _lock, _conn() as con:
        row = con.execute(
            "SELECT * FROM prices WHERE ota=? AND listing=? "
            "AND checkin=? AND checkout=?",
            (ota, listing, checkin.isoformat(), checkout.isoformat()),
        ).fetchone()
    if row is None:
        return None
    scraped_at = datetime.fromisoformat(row["scraped_at"])
    age_days = (datetime.now() - scraped_at).total_seconds() / 86400
    if age_days > TTL_DAYS:
        return None  # kedaluwarsa -> scrape ulang
    return {
        "url": row["url"],
        "currency": row["currency"],
        "price_per_night": row["price_per_night"],
        "price_total": row["price_total"],
        "available": row["available"],
        "notes": row["notes"],
        "cached_at": row["scraped_at"],
        "cache_age_days": round(age_days, 1),
    }


def put(ota, listing, checkin, checkout, row):
    """Simpan hasil scrape yang berhasil (jangan simpan error)."""
    with _lock, _conn() as con:
        con.execute(
            "INSERT OR REPLACE INTO prices VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (ota, listing, checkin.isoformat(), checkout.isoformat(),
             row.get("url"), row.get("currency"),
             row.get("price_per_night"), row.get("price_total"),
             str(row.get("available")) if row.get("available") is not None else None,
             row.get("notes"), datetime.now().isoformat(timespec="seconds")),
        )
        con.commit()
