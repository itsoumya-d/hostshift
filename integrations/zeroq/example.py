#!/usr/bin/env python3
"""Runnable end-to-end example pairing HostShift telemetry with zeroq CLI."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

_curr_dir = Path(__file__).resolve().parent
_repo_root = _curr_dir.parents[1]
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from integrations.zeroq_bridge import ZeroQConfig, ZeroQTelemetryAdapter  # noqa: E402


def run_demo() -> int:
    fixtures_path = _curr_dir / "fixtures" / "host_telemetry.json"
    events = json.loads(fixtures_path.read_text(encoding="utf-8"))

    adapter = ZeroQTelemetryAdapter(ZeroQConfig(allow_fixture_cli=True))
    t0 = time.perf_counter()
    summary = adapter.process_telemetry(events, partition="daily")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    print("=== HostShift + zeroq Telemetry Bridge ===")
    print(f"CLI command:        {' '.join(adapter.resolve_cli_command())}")
    print(f"Events evaluated:   {summary.total}")
    print(f"Before zeroq pass:  {summary.before_passed}/{summary.total}")
    print(f"After zeroq repair: {summary.after_passed}/{summary.total}")
    print(f"Envelopes repaired: {summary.repaired_count}")
    print(f"Frames > 16.0 ms:   {summary.frames_over_budget}")
    print(
        f"Medallion output:   bronze={summary.total}, "
        f"silver={summary.silver_count}, quarantine={summary.quarantine_count}"
    )
    print(f"Elapsed:            {elapsed_ms:.1f} ms")
    assert summary.after_passed == summary.total
    assert summary.total == summary.silver_count + summary.quarantine_count
    print("[SUCCESS] HostShift + zeroq pipeline completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_demo())
