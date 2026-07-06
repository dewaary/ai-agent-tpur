# Step 5: Orkestrasi job.
# Satu "chat job" = satu pertanyaan user. Di dalamnya bisa ada banyak
# task scraping (villa x OTA) yang dijalankan PARALEL via thread pool.
# Status disimpan in-memory di JOBS agar frontend bisa polling progres.

import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import browseract
from nlu import parse_message
from settings import BROWSERACT, DEFAULTS
from urls import build_jobs

JOBS = {}  # job_id -> {"status", "rows", "message", "total", "done_count"}
# Paralelisme dibatasi sesuai kuota "running tasks" paket BrowserAct Anda
EXECUTOR = ThreadPoolExecutor(
    max_workers=BROWSERACT.get("max_concurrent_tasks", 1))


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
    scrape_jobs = build_jobs(parsed["villas"], parsed["otas"],
                             checkin, checkout, DEFAULTS["adults"])

    JOBS[job_id].update(
        total=len(scrape_jobs), done_count=0,
        message=(f"Checking {len(scrape_jobs)} listings · "
                 f"{checkin.strftime('%d %b %Y')} → "
                 f"{checkout.strftime('%d %b %Y')} ({nights} nights)..."))

    rows, lock = [], threading.Lock()

    def _to_number(v):
        """'18,250,854' / 'IDR 18.250.854' / 1800.5 -> float, selain itu None."""
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, str):
            digits = re.sub(r"[^\d.]", "", v.replace(",", ""))
            try:
                return float(digits) if digits else None
            except ValueError:
                return None
        return None

    def worker(j):
        result = browseract.run_and_wait(j, checkin, checkout)
        # OTA sering hanya menampilkan total -> hitung per malam dari total
        if result.get("price_per_night") in (None, "") and nights > 0:
            total = _to_number(result.get("price_total"))
            if total:
                result["price_per_night"] = round(total / nights)
        row = {
            "ota": j["ota"], "listing": j["listing"], "url": j["url"],
            "currency": result.get("currency", ""),
            "price_per_night": result.get("price_per_night"),
            "price_total": result.get("price_total"),
            "available": result.get("available"),
            "error": result.get("error"),
            "raw": result.get("raw"),
        }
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
