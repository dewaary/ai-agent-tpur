# OTA Price Bot — The Pala Ubud

Web chat mandiri untuk mengecek harga villa di **Airbnb, Booking.com, Expedia, dan Vrbo** secara realtime. Scraping dilakukan oleh **BrowserAct** (browseract.com) via API — bot ini tidak scraping langsung, jadi tidak kena blokir OTA.

## Cara kerja

```
Anda mengetik: "harga Villa Batur 27 sampai 31 Desember di semua OTA"
        │
        ▼
app.py memparse villa + tanggal + OTA
        │
        ▼
Menyusun URL tiap OTA dengan tanggal check-in/out,
lalu menjalankan workflow BrowserAct secara paralel (API /v2/workflow/run-task)
        │
        ▼
BrowserAct membuka halaman di browser cloud-nya, mengekstrak harga
        │
        ▼
Hasil ditampilkan sebagai tabel perbandingan di chat
```

## Setup (±15 menit)

### 1. Akun & API key BrowserAct
1. Daftar di https://www.browseract.com
2. Buka **Integrations** → salin API key (format `app-xxxx`).

### 2. Buat workflow di BrowserAct
Buat **satu workflow** (bisa dipakai semua OTA) dengan:

**Input parameters** (nama harus persis):
- `target_url`
- `villa_name`
- `checkin`
- `checkout`

**Instruksi workflow** (contoh, sesuaikan):
> Open {target_url}. Close any cookie or login popup. This is a hotel/villa listing page with dates already set ({checkin} to {checkout}). Find the price for the room or villa named "{villa_name}". If the page shows multiple room types, locate the one matching "{villa_name}". Extract: currency, price per night, total price for the stay, and whether the dates are available.

**Output format** (JSON), definisikan field:
- `currency` (mis. "USD")
- `price_per_night`
- `price_total`
- `available` (true/false)
- `notes`

Salin **Workflow ID** dari halaman Workflow List.

> Opsional: buat workflow terpisah per OTA (lebih akurat karena instruksi bisa spesifik), lalu isi ID-nya per OTA di config.

### 3. Konfigurasi
Edit `config.json`:
```json
"workflow_id_default": 1234567890,      ← ID workflow Anda
"workflow_ids": {
  "airbnb": null,                        ← isi jika pakai workflow per-OTA
  "booking": null, "expedia": null, "vrbo": null
}
```
Daftar villa + ID listing Airbnb/Vrbo sudah terisi sesuai listing Anda.

### 4. Jalankan
```bash
pip install -r requirements.txt
export BROWSERACT_API_KEY="app-xxxx"     # Windows: set BROWSERACT_API_KEY=app-xxxx
python app.py
```
Buka **http://localhost:8000**

## Contoh pertanyaan yang dipahami bot

- `harga Villa Batur 27 sampai 31 Desember di semua OTA`
- `Villa Seraya A 27-31 des 2026 di Airbnb dan Vrbo`
- `semua villa 2026-12-27 s/d 2026-12-31 di booking`

Bot memahami tanggal Indonesia/Inggris ("27 sampai 31 desember", "27-31 des", ISO), nama villa (Agung, Batur, Catur, Seraya A/B, Sanghyang, "semua villa"), dan filter OTA (default: semua).

## Catatan penting

- **Durasi**: satu pengecekan semua OTA untuk satu villa = 4-6 task BrowserAct paralel, biasanya 1-3 menit. "Semua villa di semua OTA" = ±26 task — akan lama dan memakan kredit BrowserAct.
- **Kredit BrowserAct**: tiap task memakai kredit sesuai paket Anda.
- **Booking.com & Expedia** memakai satu halaman properti untuk semua villa — workflow mencari nama villa di daftar kamar halaman itu.
- **Akurasi**: harga OTA bisa berbeda per mata uang/wilayah IP browser BrowserAct. Atur proxy region di workflow BrowserAct jika perlu konsistensi.
- Untuk deploy agar bisa diakses dari mana saja: jalankan di VPS (mis. `gunicorn -w 2 -b 0.0.0.0:8000 app:app` di belakang nginx).

## Struktur file

```
ota-price-bot/
├── app.py             # server Flask + parser + integrasi BrowserAct
├── config.json        # daftar villa, ID listing, workflow ID
├── requirements.txt
└── static/index.html  # UI chat
```
