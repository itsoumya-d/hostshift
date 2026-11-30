"""Lightweight in-memory HTTP server mimicking Broadcast Control Service API for tests."""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any


class MockBroadcastHandler(BaseHTTPRequestHandler):
    expected_api_key = "dev-broadcast-key"

    # Shared class-level database for test sessions
    channels: dict[int, dict[str, Any]] = {}
    graphics: dict[int, dict[str, Any]] = {}
    rundowns: dict[int, dict[str, Any]] = {}
    activities: dict[int, list[dict[str, Any]]] = {}
    channel_live: dict[int, int | None] = {}

    @classmethod
    def reset_state(cls):
        cls.channels = {}
        cls.graphics = {}
        cls.rundowns = {}
        cls.activities = {}
        cls.channel_live = {}

    def log_message(self, format, *args):
        # Silence HTTP server stdout in test runs
        return

    def _send_json(self, status: int, data: Any):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _check_auth(self) -> bool:
        key = self.headers.get("x-api-key")
        if key != self.expected_api_key:
            self._send_json(401, {"error": "missing or invalid API key"})
            return False
        return True

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {"status": "ok"})
            return

        if not self._check_auth():
            return

        # /channels/:id/state
        m_state = re.match(r"^/channels/(\d+)/state$", self.path)
        if m_state:
            cid = int(m_state.group(1))
            if cid not in self.channels:
                self._send_json(404, {"error": f"Channel {cid} not found"})
                return
            live_rid = self.channel_live.get(cid)
            state = f"LIVE:rundown_{live_rid}" if live_rid else "IDLE"
            self._send_json(200, {"state": state, "channel_id": cid, "live_rundown_id": live_rid})
            return

        # /rundown/:id/activities
        m_act = re.match(r"^/rundown/(\d+)/activities$", self.path)
        if m_act:
            rid = int(m_act.group(1))
            acts = self.activities.get(rid, [])
            self._send_json(200, {"rundown_id": rid, "activities": acts})
            return

        self._send_json(404, {"error": "Endpoint not found"})

    def do_POST(self):
        if not self._check_auth():
            return

        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            body = json.loads(raw)
        except Exception:
            self._send_json(422, {"error": "Malformed JSON"})
            return

        if self.path == "/channels":
            cid = len(self.channels) + 1
            record = {"id": cid, "code": body.get("code"), "name": body.get("name")}
            self.channels[cid] = record
            self.channel_live[cid] = None
            self._send_json(201, record)
            return

        if self.path == "/graphics":
            gid = len(self.graphics) + 1
            record = {
                "id": gid,
                "code": body.get("code"),
                "name": body.get("name"),
                "kind": body.get("kind"),
                "payload": body.get("payload", {}),
            }
            self.graphics[gid] = record
            self._send_json(201, record)
            return

        if self.path == "/rundown":
            rid = len(self.rundowns) + 1
            cid = body.get("channel_id")
            gid = body.get("graphic_id")
            if cid not in self.channels or gid not in self.graphics:
                self._send_json(422, {"error": "Invalid channel_id or graphic_id"})
                return
            record = {
                "id": rid,
                "channel_id": cid,
                "graphic_id": gid,
                "position": body.get("position", 1),
                "state": "QUEUED",
            }
            self.rundowns[rid] = record
            self.activities[rid] = []
            self._send_json(201, record)
            return

        # /rundown/:id/preview
        m_prev = re.match(r"^/rundown/(\d+)/preview$", self.path)
        if m_prev:
            rid = int(m_prev.group(1))
            if rid not in self.rundowns:
                self._send_json(404, {"error": f"Rundown {rid} not found"})
                return
            self.rundowns[rid]["state"] = "PREVIEW"
            self.activities[rid].append({"action": "PREVIEW", "actor": body.get("actor", "system")})
            self._send_json(200, {"id": rid, "status": "PREVIEW"})
            return

        # /rundown/:id/take
        m_take = re.match(r"^/rundown/(\d+)/take$", self.path)
        if m_take:
            rid = int(m_take.group(1))
            if rid not in self.rundowns:
                self._send_json(404, {"error": f"Rundown {rid} not found"})
                return
            cid = self.rundowns[rid]["channel_id"]
            self.rundowns[rid]["state"] = "LIVE"
            self.channel_live[cid] = rid
            self.activities[rid].append({"action": "TAKE", "actor": body.get("actor", "system")})
            self._send_json(200, {"id": rid, "status": "LIVE"})
            return

        # /channels/:id/clear
        m_clr = re.match(r"^/channels/(\d+)/clear$", self.path)
        if m_clr:
            cid = int(m_clr.group(1))
            if cid not in self.channels:
                self._send_json(404, {"error": f"Channel {cid} not found"})
                return
            old_live = self.channel_live.get(cid)
            if old_live and old_live in self.rundowns:
                self.rundowns[old_live]["state"] = "CLEARED"
                actor = body.get("actor", "system")
                self.activities[old_live].append({"action": "CLEAR", "actor": actor})
            self.channel_live[cid] = None
            self._send_json(200, {"channel_id": cid, "status": "CLEARED"})
            return

        self._send_json(404, {"error": "Endpoint not found"})


class MockBroadcastServer:
    def __init__(self):
        self.server = HTTPServer(("127.0.0.1", 0), MockBroadcastHandler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        MockBroadcastHandler.reset_state()
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
