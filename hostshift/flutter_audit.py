"""Offline Flutter/Dart widget hygiene and playback telemetry audit.

Checks Dart UI source text and optional runtime frame/buffering telemetry
against deterministic mobile quality rules:

- unimplemented placeholder stubs (for example `// replaced below`)
- accessible labels on `TextField` and `ElevatedButton` widgets
- unbounded `ListView` inside a `Column`
- frame render times exceeding the 60 Hz budget (`16.67 ms` by default)
- playback buffer-ahead below the safe margin (`2000 ms` by default)
- rebuffer stall ratio above the configured ceiling (`0.02` by default)
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path


class FlutterAuditError(ValueError):
    """Raised when Dart source, telemetry, thresholds, or loaders are invalid."""


@dataclass(frozen=True)
class MediaTelemetry:
    """Optional frame render and video buffering measurements for one screen."""

    frame_times_ms: tuple[float, ...] = ()
    buffer_ahead_ms: float | None = None
    rebuffer_events: int = 0
    total_playback_ms: float = 0.0
    stall_duration_ms: float = 0.0


@dataclass(frozen=True)
class FlutterAuditResult:
    """Result of auditing one Flutter/Dart source bundle and telemetry sample."""

    passed: bool
    score: float
    violations: tuple[str, ...]
    jank_frames: int
    rebuffer_ratio: float


def _check_finite(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FlutterAuditError(f"{name} must be a finite number")
    num = float(value)
    if not math.isfinite(num):
        raise FlutterAuditError(f"{name} must be a finite number")
    return num


def _validate_telemetry(telemetry: MediaTelemetry | None) -> MediaTelemetry | None:
    if telemetry is None:
        return None
    if not isinstance(telemetry, MediaTelemetry):
        raise FlutterAuditError("telemetry must be a MediaTelemetry instance")
    if not isinstance(telemetry.frame_times_ms, tuple):
        raise FlutterAuditError("frame_times_ms must be a tuple of numbers")
    for ft in telemetry.frame_times_ms:
        num = _check_finite(ft, "frame_times_ms")
        if num < 0.0:
            raise FlutterAuditError("frame_times_ms values must be >= 0")
    if telemetry.buffer_ahead_ms is not None:
        buf = _check_finite(telemetry.buffer_ahead_ms, "buffer_ahead_ms")
        if buf < 0.0:
            raise FlutterAuditError("buffer_ahead_ms must be >= 0")
    if isinstance(telemetry.rebuffer_events, bool) or not isinstance(
        telemetry.rebuffer_events, int
    ):
        raise FlutterAuditError("rebuffer_events must be an int >= 0")
    if telemetry.rebuffer_events < 0:
        raise FlutterAuditError("rebuffer_events must be >= 0")
    total = _check_finite(telemetry.total_playback_ms, "total_playback_ms")
    stall = _check_finite(telemetry.stall_duration_ms, "stall_duration_ms")
    if total < 0.0 or stall < 0.0:
        raise FlutterAuditError("total_playback_ms and stall_duration_ms must be >= 0")
    if stall > 0.0 and total <= 0.0:
        raise FlutterAuditError("total_playback_ms must be > 0 when stall_duration_ms > 0")
    return telemetry


def _call_snippet_spans(source: str, token: str) -> list[str]:
    spans: list[str] = []
    for match in re.finditer(rf"\b{re.escape(token)}\s*\(", source):
        start = match.end() - 1
        depth = 0
        for idx in range(start, len(source)):
            if source[idx] == "(":
                depth += 1
            elif source[idx] == ")":
                depth -= 1
                if depth == 0:
                    spans.append(source[start : idx + 1])
                    break
    return spans


def audit_flutter_bundle(
    source: str,
    *,
    telemetry: MediaTelemetry | None = None,
    max_frame_ms: float = 16.67,
    min_buffer_ms: float = 2000.0,
    max_rebuffer_ratio: float = 0.02,
    source_loader: Callable[[], str] | None = None,
) -> FlutterAuditResult:
    """Audit Dart source text and optional media telemetry for release readiness."""
    if source_loader is not None:
        try:
            source = source_loader()
        except Exception as exc:
            raise FlutterAuditError(f"source loader failed: {exc}") from exc

    if not isinstance(source, str):
        raise FlutterAuditError("source must be a string")
    if not source.strip():
        raise FlutterAuditError("source must be non-empty")

    frame_limit = _check_finite(max_frame_ms, "max_frame_ms")
    if frame_limit <= 0.0:
        raise FlutterAuditError("max_frame_ms must be > 0")
    buffer_limit = _check_finite(min_buffer_ms, "min_buffer_ms")
    if buffer_limit < 0.0:
        raise FlutterAuditError("min_buffer_ms must be >= 0")
    rebuffer_limit = _check_finite(max_rebuffer_ratio, "max_rebuffer_ratio")
    if not 0.0 <= rebuffer_limit <= 1.0:
        raise FlutterAuditError("max_rebuffer_ratio must be between 0 and 1")

    checked = _validate_telemetry(telemetry)
    violations: list[str] = []

    if source.count("{") != source.count("}"):
        violations.append("syntax:unbalanced_braces")
    if re.search(r"//\s*replaced below\b|UnimplementedError\s*\(", source):
        violations.append("hygiene:unimplemented_stub")

    for span in _call_snippet_spans(source, "TextField"):
        if not re.search(r"\b(labelText|hintText|label|semanticLabel)\s*:", span):
            violations.append("a11y:textfield_missing_label")

    for span in _call_snippet_spans(source, "ElevatedButton"):
        if re.search(r"child\s*:\s*(const\s+)?(SizedBox|Text\(\s*''\s*\)|Icon\([^)]*\))", span):
            if "semanticLabel" not in span and "tooltip" not in span:
                violations.append("a11y:button_missing_label")

    if re.search(r"\bColumn\s*\(", source):
        for span in _call_snippet_spans(source, "ListView"):
            if "shrinkWrap: true" not in span and "Expanded(" not in source:
                violations.append("layout:unbounded_listview_in_column")

    jank_frames = 0
    rebuffer_ratio = 0.0
    if checked is not None:
        jank_frames = sum(1 for ft in checked.frame_times_ms if ft > frame_limit)
        if jank_frames > 0:
            violations.append(f"perf:frame_jank:{jank_frames}")
        if checked.buffer_ahead_ms is not None and checked.buffer_ahead_ms < buffer_limit:
            violations.append(f"media:low_buffer:{checked.buffer_ahead_ms:.1f}ms")
        if checked.total_playback_ms > 0.0:
            rebuffer_ratio = checked.stall_duration_ms / checked.total_playback_ms
        if rebuffer_ratio > rebuffer_limit:
            violations.append(f"media:rebuffer_ratio:{rebuffer_ratio:.4f}")

    total_checks = 6
    penalty = min(len(violations), total_checks)
    score = round((total_checks - penalty) / total_checks, 4)
    return FlutterAuditResult(
        passed=len(violations) == 0,
        score=score,
        violations=tuple(violations),
        jank_frames=jank_frames,
        rebuffer_ratio=round(rebuffer_ratio, 6),
    )


def _baseline_brace_check(source: str) -> bool:
    return bool(source.strip()) and source.count("{") == source.count("}")


_CLEAN_SCREEN = (
    "class S extends StatelessWidget { Widget build(c) { return Column(children: ["
    "TextField(decoration: InputDecoration(labelText: 'Email')), "
    "ElevatedButton(onPressed: () {}, child: Text('Go'))]); } }"
)


def evaluate_flutter_audit_suite() -> dict[str, int | float]:
    """Run the fixed 12-case audit suite comparing baseline vs full audit."""
    cases: list[tuple[str, MediaTelemetry | None, bool]] = [
        (_CLEAN_SCREEN, MediaTelemetry((12.0, 14.0), 3000.0, 0, 10000.0, 0.0), True),
        (_CLEAN_SCREEN, MediaTelemetry((16.67,), 2000.0, 1, 10000.0, 200.0), True),
        ("class S { Widget build() { return Text('ok'); }", None, False),
        ("class S { void f() { throw UnimplementedError('todo'); } }", None, False),
        ("class S { Widget b() { return TextField(obscureText: true); } }", None, False),
        ("class S { Widget b() { return ElevatedButton(child: Text('')); } }", None, False),
        ("class S { Widget b() { return Column(children: [ListView()]); } }", None, False),
        (_CLEAN_SCREEN, MediaTelemetry((12.0, 19.5), 3000.0), False),
        (_CLEAN_SCREEN, MediaTelemetry((11.0,), 1200.0), False),
        (_CLEAN_SCREEN, MediaTelemetry((11.0,), 2500.0, 2, 10000.0, 400.0), False),
        (_CLEAN_SCREEN, MediaTelemetry((10.0, 15.5, 16.0), 2500.0), True),
        (_CLEAN_SCREEN, MediaTelemetry((22.0,), 900.0, 3, 10000.0, 600.0), False),
    ]
    before_correct = 0
    after_correct = 0
    for src, tel, expected in cases:
        if _baseline_brace_check(src) == expected:
            before_correct += 1
        if audit_flutter_bundle(src, telemetry=tel).passed == expected:
            after_correct += 1
    return {
        "total_cases": len(cases),
        "before_correct": before_correct,
        "after_correct": after_correct,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint: `--eval` or `--file <path.dart>`."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--eval"]:
        summary = evaluate_flutter_audit_suite()
        print(json.dumps(summary, indent=2))
        return 0
    if len(args) == 2 and args[0] == "--file":
        path = Path(args[1])
        try:
            source = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise FlutterAuditError(f"cannot read {path}: {exc}") from exc
        result = audit_flutter_bundle(source)
        print(json.dumps(result.__dict__, indent=2))
        return 0 if result.passed else 2
    raise FlutterAuditError(f"unsupported arguments: {args}")


if __name__ == "__main__":
    raise SystemExit(main())
