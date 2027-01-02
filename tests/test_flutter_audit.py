"""Tests for hostshift.flutter_audit (bare-Python and pytest compatible)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hostshift.flutter_audit import (
    FlutterAuditError,
    MediaTelemetry,
    audit_flutter_bundle,
    evaluate_flutter_audit_suite,
    main,
)
from hostshift.render.flutter import FlutterRenderer

GOOD_DART = """
import 'package:flutter/material.dart';
class CleanScreen extends StatelessWidget {
  const CleanScreen({super.key});
  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(children: [
        TextField(decoration: InputDecoration(labelText: 'Email')),
        ElevatedButton(onPressed: () {}, child: Text('Play')),
        ListView.builder(shrinkWrap: true, itemCount: 2, itemBuilder: (_, i) => Text('$i')),
      ]),
    );
  }
}
"""


def _expect_error(fn, match: str) -> None:
    try:
        fn()
    except FlutterAuditError as exc:
        assert match in str(exc), f"Expected {match!r} in {str(exc)!r}"
        return
    raise AssertionError(f"Expected FlutterAuditError matching {match!r}")


def test_normal_clean_screen_and_healthy_telemetry_pass() -> None:
    telemetry = MediaTelemetry(frame_times_ms=(11.2, 14.8, 16.0), buffer_ahead_ms=3200.0, rebuffer_events=0, total_playback_ms=60000.0, stall_duration_ms=0.0)
    result = audit_flutter_bundle(GOOD_DART, telemetry=telemetry)
    assert result.passed and result.violations == () and result.score == 1.0
    assert result.jank_frames == 0 and result.rebuffer_ratio == 0.0


def test_empty_source_raises_clear_error() -> None:
    _expect_error(lambda: audit_flutter_bundle(""), "non-empty")
    _expect_error(lambda: audit_flutter_bundle("   \n\t "), "non-empty")


def test_malformed_inputs_and_telemetry_raise_clear_errors() -> None:
    _expect_error(lambda: audit_flutter_bundle(123), "string")  # type: ignore[arg-type]
    _expect_error(lambda: audit_flutter_bundle(GOOD_DART, max_frame_ms=0.0), "max_frame_ms")
    _expect_error(lambda: audit_flutter_bundle(GOOD_DART, min_buffer_ms=-1.0), "min_buffer_ms")
    _expect_error(lambda: audit_flutter_bundle(GOOD_DART, max_rebuffer_ratio=1.5), "max_rebuffer_ratio")
    _expect_error(lambda: audit_flutter_bundle(GOOD_DART, telemetry="bad"), "MediaTelemetry")  # type: ignore[arg-type]
    _expect_error(lambda: audit_flutter_bundle(GOOD_DART, telemetry=MediaTelemetry(frame_times_ms=(-1.0,))), "frame_times_ms")
    _expect_error(lambda: audit_flutter_bundle(GOOD_DART, telemetry=MediaTelemetry(frame_times_ms=(float("nan"),))), "finite")
    _expect_error(lambda: audit_flutter_bundle(GOOD_DART, telemetry=MediaTelemetry(buffer_ahead_ms=-10.0)), "buffer_ahead_ms")
    _expect_error(lambda: audit_flutter_bundle(GOOD_DART, telemetry=MediaTelemetry(rebuffer_events=-1)), "rebuffer_events")
    _expect_error(lambda: audit_flutter_bundle(GOOD_DART, telemetry=MediaTelemetry(stall_duration_ms=500.0, total_playback_ms=0.0)), "total_playback_ms")


def test_boundary_frame_buffer_and_rebuffer_thresholds() -> None:
    at_limit = MediaTelemetry(frame_times_ms=(16.67,), buffer_ahead_ms=2000.0, rebuffer_events=1, total_playback_ms=10000.0, stall_duration_ms=200.0)
    ok = audit_flutter_bundle(GOOD_DART, telemetry=at_limit, max_frame_ms=16.67, min_buffer_ms=2000.0, max_rebuffer_ratio=0.02)
    assert ok.passed and ok.jank_frames == 0

    over_frame = audit_flutter_bundle(GOOD_DART, telemetry=MediaTelemetry(frame_times_ms=(16.68,), buffer_ahead_ms=2000.0))
    assert not over_frame.passed and any("frame_jank" in v for v in over_frame.violations)

    under_buf = audit_flutter_bundle(GOOD_DART, telemetry=MediaTelemetry(frame_times_ms=(12.0,), buffer_ahead_ms=1999.9))
    assert not under_buf.passed and any("low_buffer" in v for v in under_buf.violations)

    over_rebuf = audit_flutter_bundle(GOOD_DART, telemetry=MediaTelemetry(stall_duration_ms=201.0, total_playback_ms=10000.0, rebuffer_events=1))
    assert not over_rebuf.passed and any("rebuffer_ratio" in v for v in over_rebuf.violations)


def test_source_loader_failure_and_missing_file_raise_clear_error() -> None:
    def boom() -> str:
        raise TimeoutError("artifact store timed out")

    _expect_error(lambda: audit_flutter_bundle("", source_loader=boom), "source loader failed")
    _expect_error(lambda: main(["--file", "/nonexistent/path/app.dart"]), "cannot read")


def test_property_deterministic_bounded_and_jank_monotone() -> None:
    base = MediaTelemetry(frame_times_ms=(10.0, 12.0), buffer_ahead_ms=3000.0)
    worse = MediaTelemetry(frame_times_ms=(10.0, 12.0, 28.0), buffer_ahead_ms=3000.0)
    r1 = audit_flutter_bundle(GOOD_DART, telemetry=base)
    r2 = audit_flutter_bundle(GOOD_DART, telemetry=base)
    r3 = audit_flutter_bundle(GOOD_DART, telemetry=worse)
    assert r1 == r2
    assert 0.0 <= r1.score <= 1.0 and 0.0 <= r3.score <= 1.0
    assert r3.score <= r1.score and r3.jank_frames == r1.jank_frames + 1


def test_eval_suite_cli_and_real_renderer_output() -> None:
    summary = evaluate_flutter_audit_suite()
    assert summary["total_cases"] == 12 and summary["after_correct"] == 12
    assert summary["before_correct"] < summary["after_correct"]

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main(["--eval"])
    assert rc == 0 and json.loads(buf.getvalue())["after_correct"] == 12
    _expect_error(lambda: main(["--bogus"]), "unsupported arguments")

    emitted = FlutterRenderer().emit({"title": "Demo", "entry": "s", "screens": [{"id": "s", "children": []}]})["generated_app.dart"]
    real_audit = audit_flutter_bundle(emitted)
    assert any("unimplemented_stub" in v for v in real_audit.violations)


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"  PASS {fn.__name__}")
    print(f"{len(tests)} assertions passed")
