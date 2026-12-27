import argparse
import json
import os
import threading
import time
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

from checker import CheckResult, check_zara_stock
from notifier import dispatch_notifications

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
EXAMPLE_CONFIG_PATH = BASE_DIR / "config.example.json"
STATIC_INDEX_PATH = BASE_DIR / "static" / "index.html"


def load_config() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        with open(EXAMPLE_CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        save_config(data)
        return data
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg: Dict[str, Any]) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


class MonitorState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.config: Dict[str, Any] = load_config()
        self.latest: Optional[CheckResult] = None
        self.logs: List[str] = []
        self.was_in_stock: bool = False

    def add_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        entry = f"[{ts}] {msg}"
        with self.lock:
            self.logs.append(entry)
            self.logs = self.logs[-100:]
        print(entry, flush=True)

    def run_check(self) -> CheckResult:
        with self.lock:
            url = self.config["product_url"]
            target_size = self.config.get("target_size", "S")
            headless = self.config.get("headless", True)
            notify_restock_only = self.config.get("notify_on_restock_only", True)
            prev_in_stock = self.was_in_stock

        self.add_log(f"Checking {url} for size {target_size}...")
        result = check_zara_stock(url, target_size=target_size, headless=headless)

        with self.lock:
            self.latest = result
            cfg_snapshot = json.loads(json.dumps(self.config))

        if result.error:
            self.add_log(f"Check error: {result.error}")
            return result

        status_text = "IN STOCK" if result.target_in_stock else "out of stock"
        self.add_log(f"{result.product_name} — Size {target_size} is {status_text}.")

        should_notify = result.target_in_stock and (not notify_restock_only or not prev_in_stock)
        if should_notify:
            title = f"Zara Restock Alert: Size {target_size} Available!"
            message = f"{result.product_name} (Size {target_size}) is back in stock! Price: {result.price or ''} {result.currency or ''}".strip()
            results = dispatch_notifications(cfg_snapshot, title, message, url)
            for r in results:
                self.add_log(f"Notification: {r}")

        with self.lock:
            self.was_in_stock = result.target_in_stock

        return result


STATE = MonitorState()


def monitor_loop(stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        STATE.run_check()
        with STATE.lock:
            interval = max(30, int(STATE.config.get("check_interval_seconds", 300)))
        stop_event.wait(interval)


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep console output focused on stock checks

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/" or self.path == "/index.html":
            html = STATIC_INDEX_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif self.path == "/api/status":
            with STATE.lock:
                payload = {
                    "config": STATE.config,
                    "latest": STATE.latest.to_dict() if STATE.latest else None,
                    "logs": list(STATE.logs),
                }
            self._send_json(payload)
        else:
            self._send_json({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length) if length > 0 else b"{}"

        if self.path == "/api/check":
            result = STATE.run_check()
            self._send_json(result.to_dict())
        elif self.path == "/api/test-notify":
            with STATE.lock:
                cfg_snapshot = json.loads(json.dumps(STATE.config))
            url = cfg_snapshot["product_url"]
            target_size = cfg_snapshot.get("target_size", "S")
            results = dispatch_notifications(
                cfg_snapshot,
                "Test Alert: Zara Restock Notifier",
                f"Test notification for size {target_size}.",
                url,
            )
            for r in results:
                STATE.add_log(f"Test notification: {r}")
            self._send_json({"results": results})
        elif self.path == "/api/config":
            try:
                incoming = json.loads(raw_body.decode("utf-8"))
                with STATE.lock:
                    STATE.config.update(incoming)
                    save_config(STATE.config)
                STATE.add_log("Configuration updated.")
                self._send_json({"ok": True})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
        else:
            self._send_json({"error": "Not found"}, status=404)


def main() -> None:
    parser = argparse.ArgumentParser(description="Zara Restock Notifier")
    parser.add_argument("--cli", action="store_true", help="Run in terminal-only mode without web dashboard")
    parser.add_argument("--once", action="store_true", help="Run a single stock check and exit (ideal for GitHub Actions / cron)")
    parser.add_argument("--port", type=int, default=8000, help="Local web dashboard port (default: 8000)")
    args = parser.parse_args()

    # Allow environment variable overrides (e.g. from GitHub Actions Secrets)
    if os.environ.get("NTFY_TOPIC"):
        STATE.config.setdefault("notifications", {}).setdefault("ntfy", {})["enabled"] = True
        STATE.config["notifications"]["ntfy"]["topic"] = os.environ["NTFY_TOPIC"]
    if os.environ.get("WEBHOOK_URL"):
        STATE.config.setdefault("notifications", {}).setdefault("webhook", {})["enabled"] = True
        STATE.config["notifications"]["webhook"]["url"] = os.environ["WEBHOOK_URL"]
    if os.environ.get("EMAIL_USERNAME") and os.environ.get("EMAIL_PASSWORD"):
        email_cfg = STATE.config.setdefault("notifications", {}).setdefault("email", {})
        email_cfg["enabled"] = True
        email_cfg["username"] = os.environ["EMAIL_USERNAME"]
        email_cfg["password"] = os.environ["EMAIL_PASSWORD"]
        email_cfg["to_email"] = os.environ.get("EMAIL_TO") or os.environ["EMAIL_USERNAME"]
        if os.environ.get("EMAIL_SMTP_HOST"):
            email_cfg["smtp_host"] = os.environ["EMAIL_SMTP_HOST"]
        if os.environ.get("EMAIL_SMTP_PORT"):
            email_cfg["smtp_port"] = int(os.environ["EMAIL_SMTP_PORT"])

    if args.once:
        STATE.run_check()
        return

    stop_event = threading.Event()
    worker = threading.Thread(target=monitor_loop, args=(stop_event,), daemon=True)
    worker.start()

    if args.cli:
        STATE.add_log("Started in CLI mode. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            stop_event.set()
            return

    server = ThreadingHTTPServer(("127.0.0.1", args.port), RequestHandler)
    STATE.add_log(f"Dashboard running at http://127.0.0.1:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        stop_event.set()
        server.server_close()


if __name__ == "__main__":
    main()
