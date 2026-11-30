#!/usr/bin/env python3
"""Runnable end-to-end example combining HostShift with llm-control-plane.

Loads a sample generation request, routes it through the adapter (using fixture
or gateway envelope), verifies and repairs the resulting UISpec schema, and
outputs an audit-grade trace ledger envelope.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

# Load adapter dynamically to support hyphenated folder names
_adapter_path = Path(__file__).resolve().parent / "adapter.py"
_spec = importlib.util.spec_from_file_location("llm_control_plane_adapter", _adapter_path)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
LLMControlPlaneAdapter = _mod.LLMControlPlaneAdapter


def run_example() -> int:
    base_dir = Path(__file__).resolve().parent
    fixtures_dir = base_dir / "fixtures"

    request_file = fixtures_dir / "sample_request.json"
    envelope_file = fixtures_dir / "sample_envelope.json"
    malformed_file = fixtures_dir / "malformed_uispec.json"

    with open(request_file, encoding="utf-8") as f:
        request_data = json.load(f)

    with open(malformed_file, encoding="utf-8") as f:
        malformed_spec = json.load(f)

    adapter = LLMControlPlaneAdapter(default_provider="cerebras")
    print(f"[1] Routing generation for task: {request_data['task_id']} ...")
    envelope = adapter.route_generation(
        prompt=request_data["prompt"],
        context=request_data,
        fixture_path=envelope_file,
    )
    print(f"    Trace ID: {envelope.get('trace_id')}")
    print(f"    Model:    {envelope.get('provider')} / {envelope.get('model')}")
    print(f"    Cost:     ${envelope.get('cost_usd'):.5f}")

    print("\n[2] Testing verify-and-repair loop on malformed UISpec ...")
    repaired_spec, success, repair_logs = adapter.verify_and_repair(malformed_spec)
    assert success is True, "Failed to repair malformed UISpec"
    for log in repair_logs:
        print(f"    {log}")

    print("\n[3] Generating audit record with trace linkage ...")
    audit_record = adapter.audit_task_run(
        task_id=request_data["task_id"],
        uispec=repaired_spec,
        metrics={
            "cost_usd": envelope.get("cost_usd"),
            "latency_ms": envelope.get("latency_ms"),
            "total_tokens": envelope.get("usage", {}).get("total_tokens", 0),
            "target_host": request_data.get("target_host", "web"),
        },
    )
    print(f"    Audit Record Version: {audit_record['record_version']}")
    print(f"    Spec SHA-256:         {audit_record['spec_sha256']}")
    print(f"    Timestamp:            {audit_record['timestamp_iso']}")
    print(f"    Status:               {audit_record['audit_status']}")

    print("\n[SUCCESS] HostShift + llm-control-plane pipeline completed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(run_example())
