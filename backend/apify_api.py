# Step 8a: Klien Apify.
# Menjalankan "Actor" (scraper siap pakai di Apify Store) secara sinkron:
# satu HTTP call -> Apify menjalankan actor -> hasil dataset langsung kembali.
# Butuh env APIFY_TOKEN (Console Apify -> Settings -> Integrations -> API token).

import json
import os
import re

import requests

from settings import CONFIG, DEFAULTS

APIFY_CFG = CONFIG.get("apify", {})
TOKEN = os.getenv("APIFY_TOKEN", "")
TIMEOUT = APIFY_CFG.get("timeout_sec", 300)
# Batas memori per run (MB). Free plan Apify: total 16384MB utk semua run,
# jadi 2048MB x 4 run paralel = 8192MB, masih aman.
MEMORY_MB = APIFY_CFG.get("memory_mb", 2048)

RUN_SYNC_URL = ("https://api.apify.com/v2/acts/{actor}/"
                "run-sync-get-dataset-items"
                "?token={token}&timeout={timeout}&memory={memory}")


def _to_number(v):
    """Parse angka dari berbagai format:
    '$1,234.56' (AS) / 'Rp 18.250.854' (ID) / '1.234,56' (EU) / 1234."""
    if isinstance(v, (int, float)):
        return float(v)
    if not isinstance(v, str):
        return None
    s = re.sub(r"[^\d.,]", "", v)
    if not s:
        return None
    if "," in s and "." in s:
        # pemisah desimal = yang muncul terakhir
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")   # 1.234,56 -> 1234.56
        else:
            s = s.replace(",", "")                     # 1,234.56 -> 1234.56
    elif "," in s:
        parts = s.split(",")
        if len(parts) == 2 and len(parts[1]) <= 2:
            s = s.replace(",", ".")                    # 12,5 -> 12.5
        else:
            s = s.replace(",", "")                     # 18,250,854
    elif s.count(".") > 1:
        s = s.replace(".", "")                         # 18.250.854
    elif "." in s and len(s.split(".")[1]) == 3:
        s = s.replace(".", "")                         # 5.498 (ribuan ID)
    try:
        return float(s)
    except ValueError:
        return None


def _norm(s):
    """Normalisasi nama kamar: lowercase, buang tanda baca/hubung."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(s).lower())).strip()


def _guess_currency(v):
    if isinstance(v, str):
        if "$" in v:
            return "USD"
        if "Rp" in v or "IDR" in v:
            return "IDR"
        m = re.match(r"\s*([A-Z]{3})\b", v)
        if m:
            return m.group(1)
    return None


def _run_actor(actor, payload):
    """Jalankan actor Apify sinkron, kembalikan list items atau dict error."""
    url = RUN_SYNC_URL.format(actor=actor, token=TOKEN, timeout=TIMEOUT,
                              memory=MEMORY_MB)
    try:
        r = requests.post(url, json=payload, timeout=TIMEOUT + 30)
    except requests.RequestException as e:
        return {"error": f"Apify connection failed: {e}"}
    if r.status_code not in (200, 201):
        return {"error": f"Apify run failed ({r.status_code}): {r.text[:200]}"}
    try:
        return r.json()
    except ValueError:
        return {"error": f"Apify returned non-JSON: {r.text[:200]}"}


def fetch(job, checkin, checkout):
    """Jalankan actor Apify untuk 1 job dan normalisasi hasil.
    Selalu mengembalikan dict; jika gagal ada key 'error'."""
    if not TOKEN:
        return {"error": "APIFY_TOKEN is not set"}
    actor = APIFY_CFG.get("actors", {}).get(job["wf"])
    if not actor:
        return {"error": f"Apify actor for '{job['wf']}' not set in config.json"}

    if job["wf"] == "booking":
        return _fetch_booking(actor, job, checkin, checkout)
    if job["wf"] == "vrbo":
        return _fetch_vrbo(actor, job, checkin, checkout)
    return _fetch_price_scraper(actor, job, checkin, checkout)


def _find_price(obj, patterns, _depth=0):
    """Cari nilai numerik pertama di dict bersarang yang nama key-nya
    mengandung salah satu pola (mis. 'total', 'night')."""
    if _depth > 4 or not isinstance(obj, dict):
        return None
    for k, v in obj.items():
        kl = k.lower()
        if any(p in kl for p in patterns):
            n = _to_number(v)
            if n:
                return n
    for v in obj.values():
        if isinstance(v, dict):
            n = _find_price(v, patterns, _depth + 1)
            if n:
                return n
    return None


def _fetch_vrbo(actor, job, checkin, checkout):
    """Vrbo: actor abotapi/vrbo-vacation-rentals-scraper.
    Mode 'url' menerima bare property ID; harga mengikuti tanggal."""
    if not job.get("property_id"):
        return {"error": "property_id missing for this listing"}

    payload = {
        "mode": "url",
        "startUrls": [str(job["property_id"])],
        "checkIn": checkin.isoformat(),
        "checkOut": checkout.isoformat(),
        "adults": DEFAULTS.get("adults", 2),
        "currency": DEFAULTS.get("currency", "USD"),
        "maxItems": 1,
        # Vrbo memakai proteksi anti-bot ketat -> wajib residential proxy
        "proxy": {"useApifyProxy": True,
                  "apifyProxyGroups": ["RESIDENTIAL"]},
    }
    items = _run_actor(actor, payload)
    if isinstance(items, dict):
        return items  # error
    if not items:
        return {"error": "Apify returned no results (dates may be unavailable)",
                "available": False}

    item = items[0]
    nights = (checkout - checkin).days
    total = _find_price(item, ("total",))
    per_night = _find_price(item, ("night", "nightly"))
    if total is None and per_night and nights > 0:
        total = per_night * nights
    if per_night is None and total and nights > 0:
        per_night = round(total / nights)

    return {
        "currency": item.get("currency") or DEFAULTS.get("currency", "USD"),
        "price_per_night": per_night,
        "price_total": total,
        "available": True if (total or per_night) else item.get("available"),
        "notes": None,
        "raw": None if (total or per_night)
               else json.dumps(item, ensure_ascii=False)[:800],
    }


def _fetch_price_scraper(actor, job, checkin, checkout):
    """Airbnb/Vrbo: actor sve/*-price-scraper (input propertyId + tanggal).
    Catatan: nama field tanggal BERBEDA antara kedua actor."""
    if not job.get("property_id"):
        return {"error": "property_id missing for this listing"}

    if job["wf"] == "vrbo":
        payload = {
            "propertyId": str(job["property_id"]),
            "arrivalDate": checkin.isoformat(),
            "departureDate": checkout.isoformat(),
            "adults": DEFAULTS.get("adults", 2),
            "children": 0,
            "infants": 0,
            "pets": False,
        }
    else:  # airbnb
        payload = {
            "propertyId": str(job["property_id"]),
            "checkIn": checkin.isoformat(),
            "checkOut": checkout.isoformat(),
            "adults": DEFAULTS.get("adults", 2),
            "children": 0,
            "infants": 0,
            "pets": 0,
        }
    items = _run_actor(actor, payload)
    if isinstance(items, dict):
        # Actor sve/* melempar exception saat tanggal tidak tersedia,
        # sehingga run berstatus FAILED. Tampilkan sbg "Unavailable",
        # bukan error.
        if "run-failed" in str(items.get("error", "")):
            return {"error": None, "available": False,
                    "currency": DEFAULTS.get("currency", "USD"),
                    "price_per_night": None, "price_total": None,
                    "notes": ("Dates likely unavailable on this OTA "
                              "(booked/blocked/min-stay) — verify via the "
                              "listing link")}
        return items  # error lain (token, kuota, dst.)
    if not items:
        return {"error": "Apify returned no results (dates may be unavailable)",
                "available": False}

    item = items[0]
    total_raw = (item.get("totalAmount") or item.get("total")
                 or item.get("price_total") or item.get("priceFormatted"))
    total = _to_number(total_raw)
    nights = (checkout - checkin).days
    per_night = round(total / nights) if (total and nights > 0) else None

    breakdown = item.get("breakdown") or {}
    notes = ", ".join(f"{k}: {v}" for k, v in breakdown.items() if v) or None

    # Mode "base": harga dasar spt yang tampil di halaman OTA.
    # Dihitung mundur dari total checkout dikurangi fee & pajak, sehingga
    # diskon (mis. promo listing baru 20%, diskon mingguan) ikut terhitung —
    # membaca baris base_rate mentah akan MELEWATKAN diskon tsb.
    if DEFAULTS.get("price_mode") == "base" and total is not None:
        deduct_keys = DEFAULTS.get(
            "airbnb_base_deduct", ["cleaning_fee", "service_fee", "taxes"])
        deduction = 0
        for k in deduct_keys:
            n = _to_number(breakdown.get(k))
            if n:
                deduction += n
        base_total = total - deduction
        if base_total > 0:
            total = round(base_total, 2)
            if nights > 0:
                per_night = round(total / nights)
            notes = f"base price (total minus fees/taxes); {notes}"

    return {
        "currency": (item.get("currency") or _guess_currency(str(total_raw))
                     or DEFAULTS["currency"]),
        "price_per_night": per_night,
        "price_total": total,
        "available": True if total else item.get("available"),
        "notes": notes,
        "raw": None if total else json.dumps(item, ensure_ascii=False)[:800],
    }


def _fetch_booking(actor, job, checkin, checkout):
    """Booking.com: actor voyager/booking-scraper.
    Input: URL hotel + tanggal. Output: hotel + roomOfferings per tipe kamar.
    job['villa'] berisi nama kamar Booking (mis. 'Two-Bedroom Villa')."""
    hotel_url = job["url"].split("?")[0]
    payload = {
        "startUrls": [{"url": hotel_url}],
        "checkIn": checkin.isoformat(),
        "checkOut": checkout.isoformat(),
        "adults": DEFAULTS.get("adults", 2),
        "rooms": 1,
        "currency": DEFAULTS.get("currency", "USD"),
        "language": "en-us",
        "maxItems": 1,
        "extractAdditionalHotelData": True,
    }
    items = _run_actor(actor, payload)
    if isinstance(items, dict):
        return items  # error
    if not items:
        return {"error": "Apify returned no results (dates may be unavailable)",
                "available": False}

    item = items[0]
    nights = (checkout - checkin).days
    target = _norm(job["villa"])

    # Cari daftar kamar (nama field bisa roomOfferings/rooms tergantung versi)
    rooms = (item.get("roomOfferings") or item.get("rooms")
             or item.get("roomTypes") or item.get("room_offerings") or [])
    price, seen = None, []
    for room in rooms:
        if isinstance(room, str):
            room = {"name": room}
        if not isinstance(room, dict):
            continue
        name = str(room.get("roomType") or room.get("roomName")
                   or room.get("room_type") or room.get("name")
                   or room.get("title") or room.get("type") or "")
        seen.append(name)
        if target and target in _norm(name):
            p = (_find_price(room, ("totalprice", "total"))
                 or _find_price(room, ("price", "amount", "rate")))
            if p:
                price = p
                break

    note = None
    raw = None
    if price is None:
        # Fallback: harga terendah properti (bukan per kamar).
        # Sertakan daftar kamar yang terlihat agar mudah didiagnosis.
        price = _to_number(item.get("price") or item.get("totalPrice"))
        note = (f'Room "{job["villa"]}" NOT matched — showing lowest '
                f'property price. Rooms seen: '
                f'{", ".join(n for n in seen if n)[:200] or "(none)"}')
        raw = json.dumps(rooms[:3] if rooms else item,
                         ensure_ascii=False)[:800]

    if price is None:
        return {"error": None, "available": item.get("available"),
                "currency": item.get("currency", DEFAULTS["currency"]),
                "price_per_night": None, "price_total": None,
                "notes": "No price found on Booking.com for these dates",
                "raw": json.dumps(item, ensure_ascii=False)[:800]}

    return {
        "currency": item.get("currency") or DEFAULTS["currency"],
        "price_per_night": round(price / nights) if nights > 0 else None,
        "price_total": price,
        "available": True,
        "notes": note,
        "raw": raw,
    }
