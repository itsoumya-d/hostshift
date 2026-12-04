"""Integration tests for HostShift + zeroq public CLI telemetry bridge."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_adapter_path = REPO_ROOT / "integrations" / "zeroq" / "adapter.py"
_spec = importlib.util.spec_from_file_location("zeroq_adapter_mod", _adapter_path)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Cannot load adapter module from {_adapter_path}")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
ZeroQConfig = _mod.ZeroQConfig
ZeroQTelemetryAdapter = _mod.ZeroQTelemetryAdapter


def test_to_envelopes_flags_over_16ms_budget() -> None:
    adapter = ZeroQTelemetryAdapter(ZeroQConfig(allow_fixture_cli=True))
    events = [
        {"run_id": "r1", "host": "web", "render_ms": 11.2, "spec_id": "checkout"},
        {"run_id": "r2", "host": "android", "render_ms": 22.4, "spec_id": "checkout"},
    ]
    envelopes = adapter.to_envelopes(events)
    assert len(envelopes) == 2
    assert envelopes[0]["topic"] == "hostshift.telemetry.web"
    assert envelopes[0]["payload"]["over_16ms_budget"] is False
    assert envelopes[0]["priority"] == 5
    assert envelopes[1]["payload"]["over_16ms_budget"] is True
    assert envelopes[1]["priority"] == 1


def test_zeroq_empty_input_raises_value_error() -> None:
    adapter = ZeroQTelemetryAdapter(ZeroQConfig(allow_fixture_cli=True))
    try:
        adapter.to_envelopes([])
        raise AssertionError("Expected ValueError for empty input")
    except ValueError as exc:
        assert "non-empty" in str(exc)


def test_zeroq_malformed_input_rejected() -> None:
    adapter = ZeroQTelemetryAdapter(ZeroQConfig(allow_fixture_cli=True))
    for bad in ([{"host": "unknown", "run_id": "r1", "render_ms": 5.0}], ["not-a-dict"]):
        try:
            adapter.to_envelopes(bad)  # type: ignore[arg-type]
            raise AssertionError("Expected ValueError for malformed event")
        except ValueError:
            pass


def test_zeroq_boundary_16ms_threshold() -> None:
    adapter = ZeroQTelemetryAdapter(ZeroQConfig(allow_fixture_cli=True))
    envelopes = adapter.to_envelopes([
        {"run_id": "b1", "host": "flutter", "render_ms": 16.0},
        {"run_id": "b2", "host": "flutter", "render_ms": 16.001},
    ])
    assert envelopes[0]["payload"]["over_16ms_budget"] is False
    assert envelopes[1]["payload"]["over_16ms_budget"] is True


def test_zeroq_cli_failure_modes() -> None:
    missing = ZeroQTelemetryAdapter(
        ZeroQConfig(cli_command=[sys.executable, "/nonexistent/zeroq-cli.py"])
    )
    try:
        missing.resolve_cli_command()
        raise AssertionError("Expected FileNotFoundError for missing CLI script")
    except FileNotFoundError:
        pass

    with tempfile.TemporaryDirectory() as tmp:
        bad_json_cli = Path(tmp) / "bad_json.py"
        bad_json_cli.write_text("print('not-json')", encoding="utf-8")
        bad_adapter = ZeroQTelemetryAdapter(
            ZeroQConfig(cli_command=[sys.executable, str(bad_json_cli)])
        )
        envs = bad_adapter.to_envelopes([{"run_id": "x1", "host": "web", "render_ms": 5.0}])
        try:
            bad_adapter.verify_envelopes(envs)
            raise AssertionError("Expected RuntimeError on invalid JSON stdout")
        except RuntimeError as exc:
            assert "invalid JSON" in str(exc)

        slow_cli = Path(tmp) / "slow.py"
        slow_cli.write_text("import time; time.sleep(2.0)", encoding="utf-8")
        slow_adapter = ZeroQTelemetryAdapter(
            ZeroQConfig(cli_command=[sys.executable, str(slow_cli)], timeout_seconds=0.1)
        )
        try:
            slow_adapter.verify_envelopes(envs)
            raise AssertionError("Expected TimeoutError on hung CLI")
        except TimeoutError as exc:
            assert "timed out" in str(exc)


def test_medallion_conservation_invariant() -> None:
    adapter = ZeroQTelemetryAdapter(ZeroQConfig(allow_fixture_cli=True))
    envelopes = [
        {
            "id": "m1",
            "topic": "hostshift.telemetry.web",
            "payload": {"run_id": "ok-1", "render_ms": 8.0},
            "timestamp": 1764840000000,
            "seq": 1,
            "ttl": 60000,
            "retryCount": 0,
        },
        {
            "id": "m2",
            "topic": "hostshift.telemetry.ios",
            "payload": {"render_ms": 18.0},
            "timestamp": 1764840001000,
            "seq": 2,
            "ttl": 60000,
            "retryCount": 0,
        },
    ]
    res = adapter.partition_stream(envelopes, key_field="run_id", partition="hourly")
    assert res["silver_count"] == 1
    assert res["quarantine_count"] == 1
    assert res["bronze_count"] == res["silver_count"] + res["quarantine_count"]


def test_e2e_example_and_real_cli_contract() -> None:
    example_path = REPO_ROOT / "integrations" / "zeroq" / "example.py"
    res = subprocess.run(
        [sys.executable, str(example_path)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    assert "Before zeroq pass:  2/4" in res.stdout
    assert "After zeroq repair: 4/4" in res.stdout
    assert "Frames > 16.0 ms:   2" in res.stdout
    assert "[SUCCESS] HostShift + zeroq pipeline completed." in res.stdout

    sibling_cli = REPO_ROOT.parent / "zeroq" / "bin" / "zeroq-cli.mjs"
    sibling_dist = REPO_ROOT.parent / "zeroq" / "dist" / "index.mjs"
    node = shutil.which("node")
    if sibling_cli.exists() and sibling_dist.exists() and node:
        real_adapter = ZeroQTelemetryAdapter(ZeroQConfig(cli_command=[node, str(sibling_cli)]))
        fixtures = json.loads(
            (REPO_ROOT / "integrations" / "zeroq" / "fixtures" / "host_telemetry.json").read_text(
                encoding="utf-8"
            )
        )
        summary = real_adapter.process_telemetry(fixtures)
        assert summary.before_passed == 2
        assert summary.after_passed == 4


if __name__ == "__main__":
    import traceback

    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = skipped = 0
    for fn in fns:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except Exception:
            failed += 1
            print(f"  FAIL  {fn.__name__}")
            traceback.print_exc()
    ran = len(fns) - failed - skipped
    print(f"\n{ran}/{len(fns)} passed, {skipped} skipped")
    sys.exit(1 if failed else 0)
