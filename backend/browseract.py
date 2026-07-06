# Step 4: Klien API BrowserAct.
# Alur per job: run-task -> poll get-task-status -> get-task -> ekstrak harga.
# Dokumentasi: https://github.com/browser-act/browseract-api-examples

import json
import re
import time

import requests

from settings import API_BASE, API_KEY, BROWSERACT, DEFAULTS, workflow_id_for


def _headers():
    return {"Authorization": f"Bearer {API_KEY}"}


def run_and_wait(job, checkin, checkout):
    """Jalankan satu workflow BrowserAct, tunggu selesai, kembalikan hasil harga.
    Selalu mengembalikan dict; jika gagal, ada key 'error'."""
    workflow_id = workflow_id_for(job["wf"])
    if not workflow_id:
        return {"error": "BrowserAct workflow ID not set in config.json"}
    if not API_KEY:
        return {"error": "BROWSERACT_API_KEY is not set"}

    # 1. Mulai task
    payload = {
        "workflow_id": workflow_id,
        "input_parameters": [
            {"name": "target_url", "value": job["url"]},
            {"name": "villa_name", "value": job["villa"]},
            {"name": "checkin", "value": checkin.isoformat()},
            {"name": "checkout", "value": checkout.isoformat()},
        ],
        "save_browser_data": True,
    }
    task_id = None
    deadline = time.time() + BROWSERACT["max_wait_sec"]
    retry_wait = BROWSERACT.get("retry_wait_sec", 20)
    while task_id is None:
        try:
            r = requests.post(f"{API_BASE}/run-task", json=payload,
                              headers=_headers(), timeout=30)
            body = r.json() if r.text else {}
            if r.status_code == 200 and "id" in body:
                task_id = body["id"]
            elif body.get("code") == 10118:  # kuota task berjalan penuh
                if time.time() > deadline:
                    return {"error": "BrowserAct task quota stayed full "
                                     "until timeout — try again later"}
                time.sleep(retry_wait)  # antre, coba lagi
            else:
                return {"error": f"run-task failed: {r.text[:200]}"}
        except requests.RequestException as e:
            return {"error": f"Connection failed: {e}"}

    # 2. Poll status sampai selesai / timeout
    start = time.time()
    while time.time() - start < BROWSERACT["max_wait_sec"]:
        time.sleep(BROWSERACT["poll_interval_sec"])
        try:
            r = requests.get(f"{API_BASE}/get-task-status",
                             params={"task_id": task_id},
                             headers=_headers(), timeout=30)
            status = r.json().get("status") if r.status_code == 200 else None
        except requests.RequestException:
            status = None  # error jaringan sementara -> coba lagi
        if status == "finished":
            break
        if status in ("failed", "canceled"):
            return {"error": f"BrowserAct task {status}"}
    else:
        return {"error": "Timed out waiting for BrowserAct"}

    # 3. Ambil hasil
    try:
        r = requests.get(f"{API_BASE}/get-task", params={"task_id": task_id},
                         headers=_headers(), timeout=30)
        task_info = r.json()
        result = extract_output(task_info)
        # Debug: jika harga tidak ketemu, sertakan respons mentah agar
        # strukturnya terlihat dan parser bisa disesuaikan.
        if result.get("price_total") is None and result.get("price_per_night") is None:
            result["raw"] = json.dumps(task_info, ensure_ascii=False)[:1500]
        return result
    except requests.RequestException as e:
        return {"error": f"Failed to fetch result: {e}"}


def extract_output(task_info):
    """Normalisasi output task BrowserAct menjadi dict harga standar.
    Struktur output bisa bervariasi (string JSON, list, dict), jadi defensif."""
    out = task_info.get("output") or task_info.get("outputs") or task_info

    # Bentuk aktual API BrowserAct: output = {"string": "<JSON>", "files": ...}
    if isinstance(out, dict) and ("string" in out or "files" in out):
        out = out.get("string") or out.get("files") or ""

    # Format umum BrowserAct: list [{"name": "...", "value": "..."}] -> dict
    if (isinstance(out, list) and out
            and all(isinstance(x, dict) and "name" in x for x in out)):
        out = {x["name"]: x.get("value") for x in out}

    if isinstance(out, str):
        # URL file hasil (mis. output_data_xxx.csv) -> unduh dulu
        if out.startswith("http") and "\n" not in out:
            try:
                out = requests.get(out, timeout=30).text
            except requests.RequestException:
                return {"raw": f"Failed to download result file: {out[:200]}"}
        # Teks CSV: baris pertama header berisi nama field harga
        first_line = out.split("\n", 1)[0].lower()
        if "," in first_line and ("price" in first_line or "currency" in first_line):
            import csv
            import io
            rows = list(csv.DictReader(io.StringIO(out)))
            if rows:
                out = rows[0]  # 1 task = 1 baris data

    if isinstance(out, str):
        try:
            out = json.loads(out)
        except ValueError:
            m = re.search(r"\{.*\}", out, re.S)
            if m:
                try:
                    out = json.loads(m.group(0))
                except ValueError:
                    return {"raw": out[:500]}
            else:
                return {"raw": out[:500]}

    if isinstance(out, list) and out:
        out = out[0] if isinstance(out[0], dict) else {"raw": str(out)[:500]}
    if not isinstance(out, dict):
        return {"raw": str(out)[:500]}

    def pick(*keys):
        for k in keys:
            for kk, vv in out.items():
                if k in kk.lower() and vv not in (None, ""):
                    return vv
        return None

    return {
        "currency": pick("currency", "mata_uang") or DEFAULTS["currency"],
        "price_per_night": pick("per_night", "nightly", "per_malam"),
        "price_total": pick("total"),
        "available": pick("available", "tersedia"),
        "notes": pick("note", "catatan"),
    }
