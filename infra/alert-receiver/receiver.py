#!/usr/bin/env python3
"""Lightweight signed webhook receiver container for testing and verification."""

import hashlib
import hmac
import json
import os
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "demo_webhook_signing_secret_12345")
PORT = int(os.getenv("PORT", "80"))


class WebhookHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Suppress standard access logs to keep output focused
        pass

    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "healthy"}\n')
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        if self.path != "/webhook":
            self.send_response(404)
            self.end_headers()
            return

        content_length = int(self.headers.get("Content-Length", 0))
        body_bytes = self.rfile.read(content_length)
        body_str = body_bytes.decode("utf-8")

        sig_header = self.headers.get("X-MicroInsight-Signature-256", "")
        ts_header = self.headers.get("X-MicroInsight-Timestamp", "")

        is_valid = False
        computed_sig = ""
        expected_sig = ""

        if sig_header and "t=" in sig_header and "v1=" in sig_header:
            try:
                parts = dict(item.split("=", 1) for item in sig_header.split(","))
                t_str = parts.get("t", "")
                expected_sig = parts.get("v1", "")

                payload_to_sign = f"{t_str}.{body_str}".encode("utf-8")
                computed_sig = hmac.new(
                    WEBHOOK_SECRET.encode("utf-8"), payload_to_sign, hashlib.sha256
                ).hexdigest()
                is_valid = hmac.compare_digest(computed_sig, expected_sig)
            except Exception as e:
                print(f"[ALERT-RECEIVER] Error parsing signature: {e}", flush=True)

        try:
            payload_json = json.loads(body_str)
            incident = payload_json.get("incident", {})
        except Exception:
            payload_json = {}
            incident = {}

        print("\n[ALERT-RECEIVER] ========================================", flush=True)
        print(f"[ALERT-RECEIVER] WEBHOOK RECEIVED: POST /webhook", flush=True)
        print(f"[ALERT-RECEIVER] Headers:", flush=True)
        print(f"                 x-microinsight-signature-256: {sig_header}", flush=True)
        print(f"                 x-microinsight-timestamp: {ts_header}", flush=True)
        print(f"[ALERT-RECEIVER] Incident Details:", flush=True)
        print(f"                 ID: {incident.get('id', 'N/A')}", flush=True)
        print(f"                 Title: {incident.get('title', 'N/A')}", flush=True)
        print(f"                 Severity: {incident.get('severity', 'N/A')}", flush=True)
        print(f"                 Root Cause Service: {incident.get('root_cause_service', 'N/A')}", flush=True)
        print(f"                 Confidence: {incident.get('confidence', 'N/A')}", flush=True)

        if is_valid:
            print(f"[ALERT-RECEIVER] SIGNATURE VERIFIED: SUCCESS (HMAC-SHA256 valid)", flush=True)
        else:
            print(f"[ALERT-RECEIVER] SIGNATURE VERIFIED: FAILED (mismatch: expected {expected_sig}, computed {computed_sig})", flush=True)
        print("[ALERT-RECEIVER] ========================================\n", flush=True)

        if is_valid:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "delivered", "signature_verified": true}\n')
        else:
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "unauthorized", "signature_verified": false}\n')


def run():
    server = HTTPServer(("0.0.0.0", PORT), WebhookHandler)
    print(f"[ALERT-RECEIVER] Listening for signed webhooks on port {PORT}...", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    run()
