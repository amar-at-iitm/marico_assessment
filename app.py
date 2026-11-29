"""
Marico AI-Powered General Trade Telecalling Agent — Web Server & REST API.

Designed for 100% platform independence:
- Runs directly with `python app.py`
- Runs inside Docker via `docker compose up --build`
- Kubernetes / Cloud Run ready (liveness & readiness probes: /healthz, /readyz, graceful SIGTERM)
- Uses Python's ThreadingHTTPServer + requests/sqlite3 so it has zero fragile web framework
  version conflicts between Python 3.11 (Docker) and Python 3.14 (local mtech_env).
"""

import os
import sys
import json
import socket
import signal
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from typing import Dict, Any

from src.business_logic import (
    DEFAULT_DB_PATH,
    get_db_connection,
    get_all_retailers_summary,
    build_retailer_call_plan,
)
from src.agent_tools import CallSessionState
from src.conversation_agent import MaricoTelecallingAgent

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

# Load .env file if present
ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.exists(ENV_PATH):
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

# Active call sessions in memory: {session_id: CallSessionState}.
# Sessions live in the pod that created them, so multi-replica deployments use
# sticky sessions or Redis. Idle sessions are evicted via SESSION_TTL_SECONDS to keep memory bounded.
ACTIVE_SESSIONS: Dict[str, CallSessionState] = {}
SESSION_LAST_SEEN: Dict[str, float] = {}
SESSION_LOCK = threading.Lock()
SESSION_TTL_SECONDS = int(os.environ.get("SESSION_TTL_SECONDS", "1800"))
POD_NAME = os.environ.get("POD_NAME") or socket.gethostname()
AGENT = MaricoTelecallingAgent()


def remember_session(session: CallSessionState) -> None:
    now = time.time()
    with SESSION_LOCK:
        ACTIVE_SESSIONS[session.session_id] = session
        SESSION_LAST_SEEN[session.session_id] = now
        expired = [sid for sid, seen in SESSION_LAST_SEEN.items() if now - seen > SESSION_TTL_SECONDS]
        for sid in expired:
            ACTIVE_SESSIONS.pop(sid, None)
            SESSION_LAST_SEEN.pop(sid, None)


def lookup_session(session_id: Any):
    with SESSION_LOCK:
        session = ACTIVE_SESSIONS.get(session_id)
        if session:
            SESSION_LAST_SEEN[session_id] = time.time()
        return session


def get_scenarios_and_products() -> Dict[str, Any]:
    conn = get_db_connection(DEFAULT_DB_PATH)
    scenarios = [dict(r) for r in conn.execute("SELECT * FROM Call_Scenarios ORDER BY Scenario_ID").fetchall()]
    products = [dict(r) for r in conn.execute("SELECT * FROM Product_Master ORDER BY SKU_ID").fetchall()]
    conn.close()
    return {"scenarios": scenarios, "products": products}


class MaricoRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Concise server logging
        sys.stdout.write(f"[Marico-AI-Server] {self.address_string()} - {format % args}\n")

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Served-By", POD_NAME)
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, filepath: str, content_type: str) -> None:
        if not os.path.exists(filepath):
            self._send_json({"error": "File not found"}, status=404)
            return
        with open(filepath, "rb") as f:
            content = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            self._send_file(os.path.join(STATIC_DIR, "index.html"), "text/html; charset=utf-8")
            return

        if path == "/healthz":
            self._send_json({"status": "ok", "pod": POD_NAME})
            return

        if path == "/readyz":
            try:
                conn = get_db_connection(DEFAULT_DB_PATH)
                conn.execute("SELECT 1 FROM Retailer_Master LIMIT 1").fetchone()
                conn.close()
                with SESSION_LOCK:
                    active = len(ACTIVE_SESSIONS)
                self._send_json({"status": "ready", "pod": POD_NAME, "active_sessions": active})
            except Exception as exc:  # pragma: no cover - surfaced to the probe
                self._send_json({"status": "not_ready", "error": str(exc)}, status=503)
            return

        if path == "/api/bootstrap":
            retailers = get_all_retailers_summary()
            meta = get_scenarios_and_products()
            has_key = bool(
                AGENT.gemini_api_key
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY")
            )
            self._send_json(
                {
                    "retailers": retailers,
                    "scenarios": meta["scenarios"],
                    "products": meta["products"],
                    "gemini_configured": has_key,
                    "gemini_model": AGENT.gemini_model,
                }
            )
            return

        if path == "/api/retailer_plan":
            retailer_id = qs.get("retailer_id", ["R003"])[0]
            override = qs.get("demo_override_dnc", ["true"])[0].lower() == "true"
            sharma_mode = qs.get("illustrative_sharma_mode", ["false"])[0].lower() == "true"
            temp_session = CallSessionState(
                retailer_id=retailer_id,
                demo_override_dnc=override,
                illustrative_sharma_mode=sharma_mode,
            )
            self._send_json(temp_session.to_dict())
            return

        if path == "/api/run_tests":
            script_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "scripts", "test_all_scenarios.py"
            )
            proc = subprocess.run(
                [sys.executable, script_path],
                capture_output=True,
                text=True,
                timeout=20,
            )
            self._send_json(
                {
                    "passed": proc.returncode == 0,
                    "output": proc.stdout + ("\n" + proc.stderr if proc.stderr else ""),
                }
            )
            return

        self._send_json({"error": f"Unknown route {path}"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            payload = json.loads(raw_body)
        except Exception:
            payload = {}

        if path == "/api/set_gemini_key":
            key = str(payload.get("api_key", "")).strip()
            model_name = str(payload.get("model", "")).strip()
            if key:
                os.environ["GEMINI_API_KEY"] = key
                AGENT.gemini_api_key = key
            else:
                os.environ.pop("GEMINI_API_KEY", None)
                AGENT.gemini_api_key = None
            if model_name:
                os.environ["GEMINI_MODEL"] = model_name
                AGENT.gemini_model = model_name
            self._send_json(
                {
                    "gemini_configured": bool(AGENT.gemini_api_key),
                    "gemini_model": AGENT.gemini_model,
                }
            )
            return

        if path == "/api/start_call":
            retailer_id = payload.get("retailer_id", "R003")
            demo_override = bool(payload.get("demo_override_dnc", True))
            sharma_mode = bool(payload.get("illustrative_sharma_mode", False))
            session = CallSessionState(
                retailer_id=retailer_id,
                demo_override_dnc=demo_override,
                illustrative_sharma_mode=sharma_mode,
            )
            remember_session(session)
            res = AGENT.start_outbound_call(session)
            self._send_json(res)
            return

        if path == "/api/chat_turn":
            session_id = payload.get("session_id")
            retailer_text = str(payload.get("text", "")).strip()
            low_asr = bool(payload.get("low_asr_confidence", False))
            session = lookup_session(session_id)
            if not session:
                session = CallSessionState(retailer_id=payload.get("retailer_id", "R003"))
                remember_session(session)
                AGENT.start_outbound_call(session)
            res = AGENT.process_retailer_turn(
                session=session,
                retailer_text=retailer_text,
                low_asr_confidence=low_asr,
            )
            self._send_json(res)
            return

        if path == "/api/gemini_stt":
            audio_b64 = payload.get("audio_base64", "")
            mime_type = payload.get("mime_type", "audio/webm")
            lang_hint = payload.get("language_hint", "Hindi / Hinglish / Indian English")
            transcript = AGENT.transcribe_audio_with_gemini(
                audio_base64=audio_b64,
                mime_type=mime_type,
                language_hint=lang_hint,
            )
            if transcript:
                self._send_json({"ok": True, "transcript": transcript})
            else:
                self._send_json(
                    {
                        "ok": False,
                        "error": "Gemini Audio STT requires an active GEMINI_API_KEY. Use the browser Web Speech mic button or configure your Gemini key.",
                    },
                    status=400,
                )
            return

        self._send_json({"error": f"Unknown POST route {path}"}, status=404)


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), MaricoRequestHandler)
    print("=" * 75)
    print(f" Marico AI General Trade Telecalling Agent running at http://localhost:{port}")
    print(f" Database: {DEFAULT_DB_PATH}")
    print(f" Gemini API Configured: {bool(AGENT.gemini_api_key)}")
    print("=" * 75)

    # Graceful shutdown on SIGTERM (Kubernetes pod termination) and Ctrl+C
    def _shutdown(signum, _frame):
        print(f"\nReceived signal {signum}, shutting down server...")
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
