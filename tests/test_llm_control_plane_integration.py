"""Integration tests for HostShift + llm-control-plane adapter."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

# Add repo root to sys.path
REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

# Load adapter dynamically
_adapter_path = REPO_ROOT / "integrations" / "llm-control-plane" / "adapter.py"
_spec = importlib.util.spec_from_file_location("llm_control_plane_adapter", _adapter_path)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
LLMControlPlaneAdapter = _mod.LLMControlPlaneAdapter


def test_adapter_initialization() -> None:
    adapter = LLMControlPlaneAdapter(
        gateway_url="https://gateway.example.com",
        default_provider="cerebras",
        default_model="llama3.1-70b",
        timeout_seconds=3.0,
    )
    assert adapter.gateway_url == "https://gateway.example.com"
    assert adapter.default_provider == "cerebras"
    assert adapter.default_model == "llama3.1-70b"
    assert adapter.timeout_seconds == 3.0


def test_route_generation_with_fixture() -> None:
    adapter = LLMControlPlaneAdapter()
    fixture = REPO_ROOT / "integrations" / "llm-control-plane" / "fixtures" / "sample_envelope.json"
    envelope = adapter.route_generation(
        prompt="Design a settings page",
        context={"task_id": "test-settings-001", "target_host": "swiftui"},
        fixture_path=fixture,
    )
    assert envelope["task_id"] == "test-settings-001"
    assert envelope["target_host"] == "swiftui"
    assert envelope["trace_id"] == "tr-hostshift-20261130-9b7e"
    assert envelope["cost_usd"] > 0.0
    assert "uispec" in envelope
    assert envelope["uispec"]["version"] == "0.2"


def test_route_generation_offline_fallback() -> None:
    adapter = LLMControlPlaneAdapter(gateway_url="http://127.0.0.1:9999", timeout_seconds=0.2)
    envelope = adapter.route_generation(
        prompt="Create profile view",
        context={"task_id": "profile-002", "target_host": "terminal"},
    )
    assert envelope["task_id"] == "profile-002"
    assert envelope["target_host"] == "terminal"
    assert envelope["trace_id"].startswith("tr-hostshift-")
    assert envelope["uispec"]["version"] == "0.2"
    assert envelope["uispec"]["entry"] == "screen_main"
    assert len(envelope["uispec"]["screens"]) == 1


def test_audit_task_run_record_schema() -> None:
    adapter = LLMControlPlaneAdapter()
    uispec = {
        "version": "0.2",
        "title": "Minimal Spec",
        "entry": "s1",
        "screens": [{"id": "s1", "title": "S1", "children": []}],
    }
    audit = adapter.audit_task_run(
        task_id="audit-task-42",
        uispec=uispec,
        metrics={
            "cost_usd": 0.002,
            "latency_ms": 110.5,
            "total_tokens": 300,
            "target_host": "android",
        },
    )
    assert audit["record_version"] == "1.0"
    assert audit["task_id"] == "audit-task-42"
    assert len(audit["spec_sha256"]) == 64
    assert audit["cost_usd"] == 0.002
    assert audit["latency_ms"] == 110.5
    assert audit["tokens"] == 300
    assert audit["target_host"] == "android"
    assert audit["audit_status"] == "verified"


def test_verify_and_repair_mechanical_defects() -> None:
    adapter = LLMControlPlaneAdapter()
    malformed = {
        "title": "Broken Spec",
        "screens": [
            {
                "title": "Unidentified Screen",
                "children": [
                    {"kind": "heading", "label": "Welcome"},
                    {"label": "Submit"},  # missing kind and id
                ],
            }
        ],
    }
    repaired, ok, logs = adapter.verify_and_repair(malformed)
    assert ok is True
    assert repaired is not None
    assert repaired["version"] == "0.2"
    assert repaired["entry"] == "screen_1"
    assert repaired["screens"][0]["id"] == "screen_1"
    assert repaired["screens"][0]["children"][0]["id"] == "node_1_1"
    assert repaired["screens"][0]["children"][1]["id"] == "node_1_2"
    assert repaired["screens"][0]["children"][1]["kind"] == "container"
    assert any("ROUND 1" in line for line in logs)


def test_verify_and_repair_non_mechanical_rejection() -> None:
    adapter = LLMControlPlaneAdapter()

    # Case 1: non-dict
    repaired, ok, logs = adapter.verify_and_repair(["not", "a", "dict"])
    assert ok is False
    assert repaired is None
    assert "NON-MECHANICAL" in logs[0]

    # Case 2: empty screens array
    repaired, ok, logs = adapter.verify_and_repair({"version": "0.2", "screens": []})
    assert ok is False
    assert repaired is None
    assert "NON-MECHANICAL" in logs[0]


def test_e2e_example_script_execution() -> None:
    example_path = REPO_ROOT / "integrations" / "llm-control-plane" / "example.py"
    res = subprocess.run(
        [sys.executable, str(example_path)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res.returncode == 0, f"example.py failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    assert "HostShift + llm-control-plane pipeline completed successfully" in res.stdout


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
