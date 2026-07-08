# Step 11: Scraper Booking.com LOKAL - tanpa Apify, tanpa AI, biaya nol.
# Playwright membuka halaman properti (semua villa ada di 1 halaman),
# membaca tabel kamar, lalu mencocokkan nama kamar per villa.
#
# Setup sekali:  pip install playwright && playwright install chromium
#
# Efisien: 1 scrape per kombinasi tanggal (di-memo 10 menit), jadi
# pertanyaan "semua villa di booking" = 1 kali buka halaman, bukan 6.

import re
import threading
import time

from apify_api import _norm, _to_number
from settings import DEFAULTS, OTAS

_lock = threading.Lock()
_memo = {}  # (checkin, checkout) -> {"rooms": [...], "ts": epoch}
_MEMO_TTL = 600

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

# Ambil variabel data internal halaman Booking (paling andal)
_JS_VAR = ("() => (typeof b_rooms_available_and_soldout !== 'undefined')"
           " ? b_rooms_available_and_soldout : null")

# Fallback: baca tabel kamar dari DOM
_JS_DOM = """() => {
  const out = [];
  let current = null;
  document.querySelectorAll('table.hprt-table tbody tr').forEach(tr => {
    const nameEl = tr.querySelector(
      '.hprt-roomtype-icon-link, .hprt-roomtype-link, [data-room-name]');
    if (nameEl) current = nameEl.textContent.trim();
    const priceEl = tr.querySelector(
      '.bui-price-display__value, .prco-valign-middle, .hprt-price-block');
    if (current && priceEl) {
      out.push({name: current, price: priceEl.textContent.trim()});
    }
  });
  return out;
}"""


def _build_url(checkin, checkout, adults):
    cur = DEFAULTS.get("currency", "IDR")
    return (f'{OTAS["booking_url"]}'
            f"?checkin={checkin.isoformat()}&checkout={checkout.isoformat()}"
            f"&group_adults={adults}&group_children=0&no_rooms=1"
            f"&selected_currency={cur}&lang=en-us")


def _price_from_text(text):
    """Ambil harga dari teks yang bisa berisi BEBERAPA angka
    (mis. harga coret + harga diskon: 'Rp 9.081.520 Rp 8.718.259').
    Tiap angka diparse terpisah, ambil yang termurah & masuk akal."""
    if isinstance(text, (int, float)):
        return _to_number(text)
    if not isinstance(text, str):
        return None
    nums = []
    for chunk in re.findall(r"\d[\d.,]*", text):
        n = _to_number(chunk)
        if n and n >= 1000:  # buang angka kecil (jml malam, persen, dll)
            nums.append(n)
    return min(nums) if nums else None


def _rooms_from_var(data):
    """Normalisasi isi b_rooms_available_and_soldout -> [{name, price}]."""
    rooms = []
    if not isinstance(data, list):
        return rooms
    for r in data:
        if not isinstance(r, dict):
            continue
        name = r.get("b_name") or r.get("b_room_name") or ""
        price = None
        for blk in r.get("b_blocks", []) or []:
            if not isinstance(blk, dict):
                continue
            p = _price_from_text(blk.get("b_raw_price") or blk.get("b_price"))
            if p and (price is None or p < price):
                price = p  # ambil tarif termurah utk tipe kamar tsb
        if name:
            rooms.append({"name": str(name), "price": price})
    return rooms


def _scrape_rooms(checkin, checkout):
    """Buka halaman Booking dan kembalikan [{name, price}] semua kamar."""
    from playwright.sync_api import sync_playwright  # import saat dipakai

    url = _build_url(checkin, checkout, DEFAULTS.get("adults", 2))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(user_agent=_UA, locale="en-US")
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            try:
                page.wait_for_selector("table.hprt-table", timeout=25000)
            except Exception:
                pass  # lanjut; mungkin var data tetap ada

            rooms = _rooms_from_var(page.evaluate(_JS_VAR))
            if not rooms:
                rooms = [{"name": r["name"],
                          "price": _price_from_text(r["price"])}
                         for r in (page.evaluate(_JS_DOM) or [])]
            return rooms
        finally:
            browser.close()


def _get_rooms(checkin, checkout):
    key = (checkin.isoformat(), checkout.isoformat())
    with _lock:  # playwright sync tidak thread-safe -> serialisasi
        hit = _memo.get(key)
        if hit and time.time() - hit["ts"] < _MEMO_TTL:
            return hit["rooms"]
        rooms = _scrape_rooms(checkin, checkout)
        if rooms:
            _memo[key] = {"rooms": rooms, "ts": time.time()}
        return rooms


def fetch(job, checkin, checkout):
    """Interface provider standar (sama dgn apify_api.fetch)."""
    try:
        rooms = _get_rooms(checkin, checkout)
    except ModuleNotFoundError:
        return {"error": "Playwright not installed - run: pip install "
                         "playwright && playwright install chromium"}
    except Exception as e:
        return {"error": f"Local Booking scrape failed: {str(e)[:150]}"}

    if not rooms:
        return {"error": "No rooms found on Booking page (bot challenge "
                         "or dates unavailable)", "available": False}

    nights = (checkout - checkin).days
    target = _norm(job["villa"])
    prices = [r["price"] for r in rooms
              if r["price"] and target and target in _norm(r["name"])]

    note, raw = None, None
    if prices:
        price = min(prices)
    else:
        avail = [r["price"] for r in rooms if r["price"]]
        price = min(avail) if avail else None
        seen = ", ".join(sorted({r["name"] for r in rooms}))[:200]
        note = (f'Room "{job["villa"]}" NOT matched - showing lowest '
                f"property price. Rooms seen: {seen or '(none)'}")
        raw = str(rooms)[:800]

    if price is None:
        return {"error": None, "available": False,
                "currency": DEFAULTS.get("currency", "IDR"),
                "price_per_night": None, "price_total": None,
                "notes": "No price found for these dates", "raw": raw}

    return {
        "currency": DEFAULTS.get("currency", "IDR"),
        "price_per_night": round(price / nights) if nights > 0 else None,
        "price_total": price,
        "available": True,
        "notes": note,
        "raw": raw,
    }
