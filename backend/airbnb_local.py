# Step 12: Scraper Airbnb LOKAL - tanpa Apify, tanpa AI, biaya nol.
# Playwright membuka halaman listing dgn tanggal + currency=IDR, lalu
# membaca harga "Rp X for N nights" di panel booking - persis harga
# pertama yang dilihat tamu (setelah diskon, sebelum pajak).
#
# Setup sekali:  pip install playwright && playwright install chromium

import re
import threading

from apify_api import _to_number
from settings import DEFAULTS

# Chromium berat -> jalankan satu per satu agar RAM laptop aman
_lock = threading.Lock()

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

_PRICE_RE = re.compile(
    r"(Rp|IDR|US\$|\$|€)\s?([\d.,]+)\s+(?:total\s+)?for\s+(\d+)\s+night",
    re.IGNORECASE)

_UNAVAILABLE_HINTS = (
    "those dates are not available",
    "dates are not available",
    "add dates for prices",  # tanggal ditolak (mis. minimum stay)
)

_CURRENCY_MAP = {"rp": "IDR", "idr": "IDR", "$": "USD", "us$": "USD",
                 "€": "EUR"}


def _parse_page_text(text, nights):
    """Ekstrak harga dari teks halaman listing Airbnb. Pure & mudah diuji."""
    low = text.lower()

    m = _PRICE_RE.search(text)
    if m:
        symbol, amount, n_shown = m.group(1), m.group(2), int(m.group(3))
        total = _to_number(amount)
        if total:
            n = n_shown or nights
            return {
                "currency": _CURRENCY_MAP.get(symbol.lower(), "IDR"),
                "price_total": total,
                "price_per_night": round(total / n) if n else None,
                "available": True,
                "notes": None,
            }

    if any(h in low for h in _UNAVAILABLE_HINTS):
        return {"currency": DEFAULTS.get("currency", "IDR"),
                "price_total": None, "price_per_night": None,
                "available": False,
                "notes": "Dates not available on Airbnb "
                         "(booked/blocked/min-stay)"}

    return None  # tidak dikenali -> biarkan pemanggil kirim raw utk debug


def _build_url(room_id, checkin, checkout, adults):
    cur = DEFAULTS.get("currency", "IDR")
    return (f"https://www.airbnb.com/rooms/{room_id}"
            f"?check_in={checkin.isoformat()}&check_out={checkout.isoformat()}"
            f"&adults={adults}&currency={cur}")


def _scrape_text(room_id, checkin, checkout):
    from playwright.sync_api import sync_playwright  # import saat dipakai

    url = _build_url(room_id, checkin, checkout, DEFAULTS.get("adults", 2))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(user_agent=_UA, locale="en-US")
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            # tunggu harga ATAU pesan tak-tersedia muncul
            try:
                page.wait_for_selector(
                    "text=/for \\d+ night|not available/i", timeout=25000)
            except Exception:
                pass
            return page.inner_text("body")
        finally:
            browser.close()


def fetch(job, checkin, checkout):
    """Interface provider standar."""
    if not job.get("property_id"):
        return {"error": "property_id missing for this listing"}

    try:
        with _lock:
            text = _scrape_text(job["property_id"], checkin, checkout)
    except ModuleNotFoundError:
        return {"error": "Playwright not installed - run: pip install "
                         "playwright && playwright install chromium"}
    except Exception as e:
        return {"error": f"Local Airbnb scrape failed: {str(e)[:150]}"}

    nights = (checkout - checkin).days
    result = _parse_page_text(text, nights)
    if result is not None:
        return result

    return {"error": None, "available": None,
            "currency": DEFAULTS.get("currency", "IDR"),
            "price_per_night": None, "price_total": None,
            "notes": "Could not find price on Airbnb page",
            "raw": re.sub(r"\s+", " ", text)[:800]}
