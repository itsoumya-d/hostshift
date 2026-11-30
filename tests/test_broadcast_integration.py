"""Integration tests verifying HostShift and Broadcast Control Service bridge."""

from __future__ import annotations

import contextlib
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from integrations.broadcast_control_service import (
    BroadcastConfig,
    BroadcastControlAdapter,
    BroadcastGovernanceBridge,
)

# Load mock server dynamically
_fixture_file = (
    Path(__file__).resolve().parents[1]
    / "integrations"
    / "broadcast-control-service"
    / "fixtures"
    / "mock_server.py"
)
_spec = importlib.util.spec_from_file_location("mock_server", _fixture_file)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Cannot load mock server from {_fixture_file}")
_mock_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mock_mod)
MockBroadcastServer = _mock_mod.MockBroadcastServer


@contextlib.contextmanager
def _server_context():
    server = MockBroadcastServer()
    server.start()
    try:
        yield server
    finally:
        server.stop()


def test_broadcast_adapter_health_check():
    """Verify /health probe returns 200 OK without requiring authentication."""
    with _server_context() as server:
        config = BroadcastConfig(base_url=server.base_url, api_key="dev-broadcast-key")
        adapter = BroadcastControlAdapter(config)
        res = adapter.health()
        assert res == {"status": "ok"}


def test_broadcast_adapter_unauthorized_when_api_key_missing():
    """Verify missing or invalid x-api-key raises PermissionError with 401 code."""
    with _server_context() as server:
        config = BroadcastConfig(base_url=server.base_url, api_key="invalid-bad-key")
        adapter = BroadcastControlAdapter(config)
        try:
            adapter.create_channel(code="CH-01", name="Channel One")
            raise AssertionError("Expected PermissionError was not raised")
        except PermissionError as err:
            assert "Unauthorized (401)" in str(err)


def test_broadcast_adapter_end_to_end_preview_and_take():
    """Verify full state machine progression: channel -> graphic -> rundown -> preview -> take -> clear."""
    with _server_context() as server:
        config = BroadcastConfig(base_url=server.base_url, api_key="dev-broadcast-key")
        adapter = BroadcastControlAdapter(config)

        channel = adapter.create_channel(code="SPORT-01", name="Sports Live")
        cid = channel["id"]
        assert cid > 0

        graphic = adapter.create_graphic(
            code="SCORE-L3",
            name="Scoreboard Lower Third",
            kind="scoreboard",
            payload={"home": "A", "away": "B"},
        )
        gid = graphic["id"]
        assert gid > 0

        rundown = adapter.add_rundown(channel_id=cid, graphic_id=gid, position=1)
        rid = rundown["id"]
        assert rid > 0
        assert rundown["state"] == "QUEUED"

        prev = adapter.preview(rundown_id=rid, actor="operator-1")
        assert prev["status"] == "PREVIEW"

        take_res = adapter.take(rundown_id=rid, actor="director-1")
        assert take_res["status"] == "LIVE"

        state = adapter.get_channel_state(channel_id=cid)
        assert state["state"] == f"LIVE:rundown_{rid}"
        assert state["live_rundown_id"] == rid

        clear_res = adapter.clear(channel_id=cid, actor="director-1")
        assert clear_res["status"] == "CLEARED"

        cleared_state = adapter.get_channel_state(channel_id=cid)
        assert cleared_state["state"] == "IDLE"
        assert cleared_state["live_rundown_id"] is None


def test_broadcast_governance_dispatches_verified_uispec():
    """Verify HostShift governance bridge registers evaluated UISpec and auto-promotes to live."""
    with _server_context() as server:
        config = BroadcastConfig(base_url=server.base_url, api_key="dev-broadcast-key")
        adapter = BroadcastControlAdapter(config)
        bridge = BroadcastGovernanceBridge(adapter)

        channel = adapter.create_channel(code="NEWS-01", name="News 24/7")
        cid = channel["id"]

        result = bridge.publish_verified_spec(
            spec_id="breaking_news_ticker",
            kind="ticker",
            verified_hosts=["web", "ios", "terminal"],
            interaction_parity=0.88,
            channel_id=cid,
            actor="hostshift-ci",
            auto_take=True,
        )

        assert result.is_live is True
        assert result.channel_state == f"LIVE:rundown_{result.rundown_id}"
        assert result.audit_event_count == 2  # PREVIEW and TAKE events


def test_broadcast_adapter_handles_downstream_connection_failure():
    """Verify connecting to unreachable endpoint raises ConnectionError with helpful diagnostic."""
    dead_config = BroadcastConfig(
        base_url="http://127.0.0.1:59999", api_key="test-key", timeout=1.0
    )
    adapter = BroadcastControlAdapter(dead_config)

    try:
        adapter.health()
        raise AssertionError("Expected ConnectionError was not raised")
    except ConnectionError as err:
        assert "Failed to connect to Broadcast Control Service" in str(err)


def test_broadcast_rundown_state_invariance():
    """Invariant: taking a second rundown item on the same channel replaces the active live item."""
    with _server_context() as server:
        config = BroadcastConfig(base_url=server.base_url, api_key="dev-broadcast-key")
        adapter = BroadcastControlAdapter(config)

        channel = adapter.create_channel(code="INV-01", name="Invariant Test Channel")
        cid = channel["id"]

        g1 = adapter.create_graphic(code="G1", name="Graphic 1", kind="lower_third")
        g2 = adapter.create_graphic(code="G2", name="Graphic 2", kind="lower_third")

        r1 = adapter.add_rundown(channel_id=cid, graphic_id=g1["id"], position=1)
        r2 = adapter.add_rundown(channel_id=cid, graphic_id=g2["id"], position=2)

        adapter.preview(rundown_id=r1["id"], actor="op")
        adapter.take(rundown_id=r1["id"], actor="op")

        s1 = adapter.get_channel_state(channel_id=cid)
        assert s1["live_rundown_id"] == r1["id"]

        # Taking r2 displaces r1 as the single live graphic on the channel
        adapter.preview(rundown_id=r2["id"], actor="op")
        adapter.take(rundown_id=r2["id"], actor="op")

        s2 = adapter.get_channel_state(channel_id=cid)
        assert s2["live_rundown_id"] == r2["id"]


if __name__ == "__main__":
    import traceback

    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = skipped = 0
    for fn in fns:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except unittest.SkipTest as exc:
            skipped += 1
            print(f"  SKIP  {fn.__name__}  ({exc})")
        except Exception:
            failed += 1
            print(f"  FAIL  {fn.__name__}")
            traceback.print_exc()
    ran = len(fns) - failed - skipped
    print(f"\n{ran}/{len(fns)} passed, {skipped} skipped")
    sys.exit(1 if failed else 0)
