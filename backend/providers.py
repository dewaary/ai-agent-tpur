# Step 8b: Dispatcher provider.
# Tiap OTA memakai sumber data yang diatur di config.json:
#   "providers": {"airbnb": "apify", "vrbo": "apify",
#                 "booking": "apify", "expedia": "disabled"}
# Menambah provider baru = tulis modul dgn fungsi fetch(job, checkin, checkout)
# yang mengembalikan dict {currency, price_per_night, price_total,
# available, notes, [error], [raw]} lalu daftarkan di _PROVIDERS.

import airbnb_local
import apify_api
import booking_local
from settings import CONFIG

# Scraper buatan sendiri (Playwright, biaya nol) per OTA
_LOCAL = {
    "booking": booking_local.fetch,
    "airbnb": airbnb_local.fetch,
}


def _local(job, checkin, checkout):
    fn = _LOCAL.get(job["wf"])
    if fn is None:
        return {"error": f"No local scraper for {job['ota']} yet"}
    return fn(job, checkin, checkout)


def _disabled(job, checkin, checkout):
    return {"error": f"{job['ota']} is disabled in config.json (providers)"}


_PROVIDERS = {
    "apify": apify_api.fetch,
    "local": _local,
    "disabled": _disabled,
}

_MAPPING = CONFIG.get("providers", {})


def fetch(job, checkin, checkout):
    name = _MAPPING.get(job["wf"], "disabled")
    fn = _PROVIDERS.get(name)
    if fn is None:
        return {"error": f"Unknown provider '{name}' for {job['wf']}"}
    result = fn(job, checkin, checkout)
    result["source"] = name
    return result
