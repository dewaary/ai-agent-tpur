# Step 2: Parser pesan (NLU sederhana berbasis aturan).
# Input : kalimat bebas (Indonesia/Inggris)
# Output: villa yang dimaksud, rentang tanggal, dan OTA yang diminta.

import re
from datetime import date

from settings import VILLAS

MONTHS = {
    "januari": 1, "jan": 1, "january": 1,
    "februari": 2, "feb": 2, "february": 2,
    "maret": 3, "mar": 3, "march": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "jun": 6, "june": 6,
    "juli": 7, "jul": 7, "july": 7,
    "agustus": 8, "agu": 8, "aug": 8, "august": 8,
    "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "okt": 10, "oct": 10, "october": 10,
    "november": 11, "nov": 11,
    "desember": 12, "des": 12, "dec": 12, "december": 12,
}
# Nama bulan panjang harus dicoba lebih dulu agar "desember" tidak cocok sebagai "des"
MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))
SEP_RE = r"(?:sampai|hingga|s/?d|to|-|–|—)"

OTA_KEYWORDS = {
    "airbnb": ["airbnb"],
    "booking": ["booking"],
    "expedia": ["expedia"],
    "vrbo": ["vrbo"],
}


def _year_for(month: int, day: int, explicit_year):
    """Jika tahun tidak disebut, pakai kejadian berikutnya (tahun ini/depan)."""
    if explicit_year:
        return explicit_year
    today = date.today()
    y = today.year
    if date(y, month, day) < today:
        y += 1
    return y


def parse_dates(text: str):
    """Kembalikan (checkin, checkout) sebagai date, atau None jika tak dikenali."""
    t = text.lower()

    # Format ISO: 2026-12-27 s/d 2026-12-31
    iso = re.findall(r"(\d{4})-(\d{2})-(\d{2})", t)
    if len(iso) >= 2:
        d1, d2 = date(*map(int, iso[0])), date(*map(int, iso[1]))
        return (d1, d2) if d1 < d2 else (d2, d1)

    year_m = re.search(r"\b(20\d{2})\b", t)
    year = int(year_m.group(1)) if year_m else None

    # "27 desember sampai 2 januari" (dua bulan, bisa lintas tahun)
    m = re.search(
        rf"(\d{{1,2}})\s*({MONTH_RE})\s*{SEP_RE}\s*(\d{{1,2}})\s*({MONTH_RE})", t)
    if m:
        d1, mo1 = int(m.group(1)), MONTHS[m.group(2)]
        d2, mo2 = int(m.group(3)), MONTHS[m.group(4)]
        y1 = _year_for(mo1, d1, year)
        y2 = y1 if mo2 >= mo1 else y1 + 1
        return date(y1, mo1, d1), date(y2, mo2, d2)

    # "27 sampai 31 desember" / "27-31 des"
    m = re.search(rf"(\d{{1,2}})\s*{SEP_RE}\s*(\d{{1,2}})\s*({MONTH_RE})", t)
    if m:
        d1, d2, mo = int(m.group(1)), int(m.group(2)), MONTHS[m.group(3)]
        y = _year_for(mo, d1, year)
        return date(y, mo, d1), date(y, mo, d2)

    # Gaya Inggris, bulan di depan: "Dec 27 to 31" / "Dec 27 to Jan 2"
    m = re.search(rf"({MONTH_RE})\s*(\d{{1,2}})\s*{SEP_RE}\s*"
                  rf"(?:({MONTH_RE})\s*)?(\d{{1,2}})", t)
    if m:
        mo1, d1 = MONTHS[m.group(1)], int(m.group(2))
        mo2 = MONTHS[m.group(3)] if m.group(3) else mo1
        d2 = int(m.group(4))
        y1 = _year_for(mo1, d1, year)
        y2 = y1 if mo2 >= mo1 else y1 + 1
        return date(y1, mo1, d1), date(y2, mo2, d2)

    return None


def parse_villas(text: str):
    """Cocokkan nama villa dari keyword di config. 'semua villa' = semuanya."""
    t = text.lower()
    if "semua villa" in t or "all villa" in t or "all villas" in t:
        return VILLAS
    hits = [v for v in VILLAS if any(k in t for k in v["keywords"])]
    if not hits and "seraya" in t:  # "seraya" tanpa A/B -> keduanya
        hits = [v for v in VILLAS if "seraya" in v["name"].lower()]
    return hits


def parse_otas(text: str):
    """OTA yang disebut di pesan; default: semua OTA."""
    t = text.lower()
    chosen = [ota for ota, kws in OTA_KEYWORDS.items() if any(k in t for k in kws)]
    return chosen or list(OTA_KEYWORDS)


def parse_message(text: str):
    """Gabungan: dict siap pakai untuk pipeline, atau pesan error."""
    villas = parse_villas(text)
    dates = parse_dates(text)
    if not villas:
        return {"error": 'Villa not recognized. Try: "Villa Batur", '
                         '"Seraya A", or "all villas".'}
    if not dates:
        return {"error": 'Dates not recognized. Try: "Dec 27 to 31" '
                         'or "2026-12-27 to 2026-12-31".'}
    return {"villas": villas, "checkin": dates[0], "checkout": dates[1],
            "otas": parse_otas(text)}
