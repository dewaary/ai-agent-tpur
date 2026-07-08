# Step 5: Orkestrasi job.
# Satu "chat job" = satu pertanyaan user. Di dalamnya bisa ada banyak
# task scraping (villa x OTA) yang dijalankan PARALEL via thread pool.
# Status disimpan in-memory di JOBS agar frontend bisa polling progres.

import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import cache
import fx
import providers
from nlu import parse_message
from settings import CONFIG, DEFAULTS
from urls import build_jobs

JOBS = {}  # job_id -> {"status", "rows", "message", "total", "done_count"}
# Paralelisme run Apify (free plan Apify umumnya mengizinkan hingga 25 run)
EXECUTOR = ThreadPoolExecutor(
    max_workers=CONFIG.get("apify", {}).get("max_concurrent_runs", 8))


def start_chat_job(message: str) -> str:
    """Buat job baru, proses di background, kembalikan job_id."""
    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {"status": "running", "rows": [], "message": "Starting...",
                    "created": datetime.now().isoformat()}
    threading.Thread(target=_process, args=(job_id, message), daemon=True).start()
    return job_id


def get_job(job_id: str):
    return JOBS.get(job_id)


def _process(job_id: str, message: str):
    parsed = parse_message(message)
    if "error" in parsed:
        JOBS[job_id].update(status="done", message=parsed["error"])
        return

    checkin, checkout = parsed["checkin"], parsed["checkout"]
    nights = (checkout - checkin).days
    # "refresh"/"terbaru" di pesan = abaikan cache, scrape ulang
    force_refresh = any(k in message.lower()
                        for k in ("refresh", "terbaru", "ulang"))
    scrape_jobs = build_jobs(parsed["villas"], parsed["otas"],
                             checkin, checkout, DEFAULTS["adults"])

    JOBS[job_id].update(
        total=len(scrape_jobs), done_count=0,
        message=(f"Checking {len(scrape_jobs)} listings · "
                 f"{checkin.strftime('%d %b %Y')} → "
                 f"{checkout.strftime('%d %b %Y')} ({nights} nights)..."))

    rows, lock = [], threading.Lock()

    from apify_api import _to_number  # parser angka multi-format (AS/ID/EU)

    def worker(j):
        # 1. Cek cache dulu (kecuali diminta refresh) -> jawaban instan
        result = None
        from_cache = False
        if not force_refresh:
            cached = cache.get(j["ota"], j["listing"], checkin, checkout)
            if cached:
                result, from_cache = cached, True
        # 2. Tidak ada di cache -> ambil dari provider OTA tsb (Apify)
        if result is None:
            result = providers.fetch(j, checkin, checkout)
        # OTA sering hanya menampilkan total -> hitung per malam dari total
        if result.get("price_per_night") in (None, "") and nights > 0:
            total = _to_number(result.get("price_total"))
            if total:
                result["price_per_night"] = round(total / nights)

        # Samakan mata uang dgn tampilan (mis. hasil Airbnb USD -> IDR)
        target = DEFAULTS.get("currency", "IDR").upper()
        cur = (result.get("currency") or "").upper()
        if cur == "USD" and cur != target and not result.get("cached_at"):
            rate = fx.usd_to(target)
            if rate:
                for k in ("price_per_night", "price_total"):
                    v = _to_number(result.get(k))
                    if v is not None:
                        result[k] = round(v * rate)
                result["currency"] = target
                extra = f"converted from USD @ {round(rate):,}"
                result["notes"] = (f"{result['notes']}; {extra}"
                                   if result.get("notes") else extra)
        row = {
            "ota": j["ota"], "listing": j["listing"], "url": j["url"],
            "currency": result.get("currency", ""),
            "price_per_night": result.get("price_per_night"),
            "price_total": result.get("price_total"),
            "available": result.get("available"),
            "error": result.get("error"),
            "raw": result.get("raw"),
            "cached_at": result.get("cached_at"),
            "cache_age_days": result.get("cache_age_days"),
        }
        # 3. Simpan hasil scrape yang sukses & berisi harga ke cache
        if (not from_cache and not row["error"]
                and row["price_total"] is not None):
            cache.put(j["ota"], j["listing"], checkin, checkout, row)
        with lock:
            rows.append(row)
            JOBS[job_id]["done_count"] += 1
            JOBS[job_id]["rows"] = sorted(rows, key=lambda r: (r["listing"], r["ota"]))

    futures = [EXECUTOR.submit(worker, j) for j in scrape_jobs]
    for f in futures:
        f.result()  # tunggu semua selesai (exception ikut terangkat di sini)

    JOBS[job_id].update(
        status="done",
        message=(f"Done. {checkin.strftime('%d %b %Y')} → "
                 f"{checkout.strftime('%d %b %Y')} ({nights} nights), "
                 f"{DEFAULTS['adults']} guests."))
