#!/usr/bin/env python3
"""Runnable example connecting HostShift verification to Broadcast Control Service."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_curr_dir = Path(__file__).resolve().parent
_repo_root = _curr_dir.parents[1]
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from integrations.broadcast_control_service import (  # noqa: E402
    BroadcastConfig,
    BroadcastControlAdapter,
    BroadcastGovernanceBridge,
)

# Load mock server
_mock_file = _curr_dir / "fixtures" / "mock_server.py"
_spec = importlib.util.spec_from_file_location("mock_server", _mock_file)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Cannot load mock server from {_mock_file}")
_mock_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mock_mod)
MockBroadcastServer = _mock_mod.MockBroadcastServer


def run_demo():
    print("=== HostShift x Broadcast Control Service Integration Demo ===")

    # 1. Boot local mock server simulating Fastify REST API
    server = MockBroadcastServer()
    server.start()
    print(f"1. Started Broadcast Control Service on {server.base_url}")

    try:
        config = BroadcastConfig(base_url=server.base_url, api_key="dev-broadcast-key")
        adapter = BroadcastControlAdapter(config)
        bridge = BroadcastGovernanceBridge(adapter)

        # 2. Check health
        health = adapter.health()
        print(f"2. Health probe: {health}")

        # 3. Create broadcast channel
        channel = adapter.create_channel(code="MAIN-LIVE-01", name="National Sports Broadcast")
        cid = channel["id"]
        print(f"3. Created Channel: ID={cid}, Code={channel['code']}")

        # 4. Promote verified HostShift UISpec (e.g. Finance Summary Ticker)
        result = bridge.publish_verified_spec(
            spec_id="ticker_finance_v2",
            kind="ticker",
            verified_hosts=["web", "terminal", "ios"],
            interaction_parity=0.92,
            channel_id=cid,
            actor="hostshift-auto-ci",
            auto_take=True,
        )
        print(f"4. Published Spec to Rundown: {result.details}")
        print(f"   Live status: {result.is_live}, Channel state: {result.channel_state}")

        # 5. Clear on-air graphic
        adapter.clear(channel_id=cid, actor="director-console")
        post_clear_state = adapter.get_channel_state(channel_id=cid)
        print(f"5. Cleared Channel: New state = {post_clear_state['state']}")

        print("=== Integration Demo Completed Successfully ===")
    finally:
        server.stop()


if __name__ == "__main__":
    run_demo()
