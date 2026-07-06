# Step 6: Server API (Flask).
# Endpoint:
#   POST /api/chat          {"message": "..."}  -> {"job_id": "..."}
#   GET  /api/job/<job_id>                      -> status + rows (untuk polling)
#   GET  /                  UI chat (../static/index.html) jika ada
#
# Jalankan: python server.py  ->  http://localhost:8000

import os

from flask import Flask, jsonify, request, send_from_directory

import jobs
from settings import API_KEY

STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "static")

app = Flask(__name__)


@app.route("/")
def index():
    if os.path.exists(os.path.join(STATIC_DIR, "index.html")):
        return send_from_directory(STATIC_DIR, "index.html")
    return jsonify({"ok": True, "hint": "POST /api/chat {'message': '...'}"})


@app.route("/api/chat", methods=["POST"])
def chat():
    message = (request.json or {}).get("message", "").strip()
    if not message:
        return jsonify({"error": "Empty message"}), 400
    return jsonify({"job_id": jobs.start_chat_job(message)})


@app.route("/api/job/<job_id>")
def job_status(job_id):
    job = jobs.get_job(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job)


if __name__ == "__main__":
    print("OTA Price Bot backend → http://localhost:8000")
    if not API_KEY:
        print("WARNING: BROWSERACT_API_KEY is not set!")
    app.run(host="0.0.0.0", port=8000, debug=False)
