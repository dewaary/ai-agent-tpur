# Step 3: URL builder.
# Menyusun URL tiap OTA dengan tanggal check-in/out sudah terpasang,
# lalu mengembalikan daftar "job scraping" (1 job = 1 halaman yang dicek).
#
# Catatan: Airbnb & Vrbo punya 1 URL per villa; Booking.com & Expedia
# memakai 1 halaman properti untuk semua villa (scraper
# mencari nama villa di daftar kamar halaman itu).

from settings import OTAS


def build_jobs(villas, otas, checkin, checkout, adults):
    ci, co = checkin.isoformat(), checkout.isoformat()
    jobs = []
    for v in villas:
        if "airbnb" in otas:
            for lst in v.get("airbnb", []):
                jobs.append({
                    "ota": "Airbnb",
                    "wf": "airbnb",
                    "listing": f'{v["name"]} ({lst["label"]})',
                    "villa": v["name"],
                    "property_id": lst["id"],
                    "url": (f'https://www.airbnb.com/rooms/{lst["id"]}'
                            f"?check_in={ci}&check_out={co}&adults={adults}"),
                })
        if "vrbo" in otas and v.get("vrbo"):
            jobs.append({
                "ota": "Vrbo",
                "wf": "vrbo",
                "listing": v["name"],
                "villa": v["name"],
                "property_id": v["vrbo"],
                "url": (f'https://www.vrbo.com/{v["vrbo"]}'
                        f"?startDate={ci}&endDate={co}&adults={adults}"),
            })
        if "booking" in otas:
            # Booking.com memakai nama kamar generik ("Two-Bedroom Villa"),
            # bukan nama villa -> kirim booking_room agar AI menemukannya.
            jobs.append({
                "ota": "Booking.com",
                "wf": "booking",
                "listing": v["name"],
                "villa": v.get("booking_room", v["name"]),
                "url": (f'{OTAS["booking_url"]}'
                        f"?checkin={ci}&checkout={co}&group_adults={adults}"),
            })
        if "expedia" in otas:
            jobs.append({
                "ota": "Expedia",
                "wf": "expedia",
                "listing": v["name"],
                "villa": v["name"],
                "url": (f'{OTAS["expedia_url"]}'
                        f"?chkin={ci}&chkout={co}&adults={adults}"),
            })
    return jobs
