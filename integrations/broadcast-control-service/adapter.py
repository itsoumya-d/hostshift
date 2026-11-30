"""HTTP Client Adapter for Broadcast Control Service."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BroadcastConfig:
    """Connection parameters for Broadcast Control Service."""

    base_url: str
    api_key: str
    timeout: float = 10.0

    def __post_init__(self):
        if not self.base_url:
            raise ValueError("base_url must not be empty")
        if not self.api_key:
            raise ValueError("api_key must not be empty")


class BroadcastControlAdapter:
    """REST API adapter communicating with Broadcast Control Service."""

    def __init__(self, config: BroadcastConfig):
        self.config = config
        self.base_url = config.base_url.rstrip("/")

    def _request(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None = None,
        use_auth: bool = True,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {"Content-Type": "application/json"}
        if use_auth:
            headers["x-api-key"] = self.config.api_key

        body = json.dumps(data).encode("utf-8") if data is not None else None
        req = urllib.request.Request(url, data=body, headers=headers, method=method)

        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as err:
            err_body = err.read().decode("utf-8", errors="replace")
            if err.code == 401:
                raise PermissionError(f"Unauthorized (401): {err_body}") from err
            if err.code == 404:
                raise FileNotFoundError(f"Not Found (404): {err_body}") from err
            if err.code == 422:
                raise ValueError(f"Validation Error (422): {err_body}") from err
            raise RuntimeError(f"HTTP Error {err.code}: {err_body}") from err
        except urllib.error.URLError as err:
            msg = f"Failed to connect to Broadcast Control Service at {url}: {err}"
            raise ConnectionError(msg) from err

    def health(self) -> dict[str, Any]:
        """Check system health status (unauthenticated)."""
        return self._request("GET", "/health", use_auth=False)

    def create_channel(self, code: str, name: str) -> dict[str, Any]:
        """Register a new broadcast channel."""
        if not code or not name:
            raise ValueError("code and name must be non-empty strings")
        return self._request("POST", "/channels", {"code": code, "name": name})

    def create_graphic(
        self,
        code: str,
        name: str,
        kind: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Register a graphic asset (lower_third, scoreboard, ticker)."""
        allowed_kinds = {"lower_third", "scoreboard", "ticker"}
        if kind not in allowed_kinds:
            raise ValueError(f"Invalid graphic kind '{kind}'. Allowed: {allowed_kinds}")
        return self._request(
            "POST",
            "/graphics",
            {"code": code, "name": name, "kind": kind, "payload": payload or {}},
        )

    def add_rundown(self, channel_id: int, graphic_id: int, position: int) -> dict[str, Any]:
        """Enqueue graphic into channel rundown."""
        if channel_id <= 0 or graphic_id <= 0 or position <= 0:
            raise ValueError("channel_id, graphic_id, and position must be positive integers")
        return self._request(
            "POST",
            "/rundown",
            {"channel_id": channel_id, "graphic_id": graphic_id, "position": position},
        )

    def preview(self, rundown_id: int, actor: str) -> dict[str, Any]:
        """Move rundown item into preview state."""
        if rundown_id <= 0 or not actor:
            raise ValueError("rundown_id must be positive and actor non-empty")
        return self._request("POST", f"/rundown/{rundown_id}/preview", {"actor": actor})

    def take(self, rundown_id: int, actor: str) -> dict[str, Any]:
        """Take previewed rundown item live on air."""
        if rundown_id <= 0 or not actor:
            raise ValueError("rundown_id must be positive and actor non-empty")
        return self._request("POST", f"/rundown/{rundown_id}/take", {"actor": actor})

    def clear(self, channel_id: int, actor: str) -> dict[str, Any]:
        """Clear active on-air graphic from channel."""
        if channel_id <= 0 or not actor:
            raise ValueError("channel_id must be positive and actor non-empty")
        return self._request("POST", f"/channels/{channel_id}/clear", {"actor": actor})

    def get_channel_state(self, channel_id: int) -> dict[str, Any]:
        """Query real-time on-air channel status."""
        if channel_id <= 0:
            raise ValueError("channel_id must be a positive integer")
        return self._request("GET", f"/channels/{channel_id}/state")

    def get_rundown_activities(self, rundown_id: int) -> dict[str, Any]:
        """Query audit trail for specific rundown item."""
        if rundown_id <= 0:
            raise ValueError("rundown_id must be a positive integer")
        return self._request("GET", f"/rundown/{rundown_id}/activities")
