"""Fixed-corpus latency, throughput, and parity benchmark across all 5 HostShift targets."""

from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("HOSTSHIFT_ALLOW_SIMULATED", "1")

from hostshift.metrics import accessibility_parity, render_parity  # noqa: E402
from hostshift.render import (  # noqa: E402
    HOSTS,
    ReferenceSession,
    get_renderer,
    intended_tree,
    open_session,
)
from hostshift.render.semantics import validate_spec  # noqa: E402


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    return ordered[idx]


def run_benchmark(
    specs_dir: pathlib.Path,
    hosts: tuple[str, ...] = HOSTS,
) -> dict[str, Any]:
    """Benchmark emission, simulated session lowering, and parity across reference hosts."""
    if not specs_dir.is_dir():
        raise FileNotFoundError(f"specs directory not found: {specs_dir}")
    spec_paths = sorted(specs_dir.glob("*.json"))
    if not spec_paths:
        raise ValueError(f"no .json spec files found in {specs_dir}")

    specs: list[tuple[str, dict[str, Any]]] = []
    for path in spec_paths:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"malformed JSON spec {path.name}: {exc}") from exc
        if not isinstance(payload, dict) or not payload:
            raise ValueError(f"spec {path.name} must be a non-empty JSON object")
        validate_spec(payload)
        specs.append((path.stem, payload))

    ref_trees = {name: intended_tree(sp, ReferenceSession(sp)._state) for name, sp in specs}

    per_host: list[dict[str, Any]] = []
    for host in hosts:
        latencies_ms: list[float] = []
        rp_scores: list[float] = []
        ap_scores: list[float] = []
        total_files = 0
        passed = 0
        total_t0 = time.perf_counter()
        for name, spec in specs:
            t0 = time.perf_counter()
            emitted = get_renderer(host).emit(spec)
            session = open_session(spec, host, simulated=True)
            got = session.widget_tree()
            rp = render_parity(ref_trees[name], got)
            ap = accessibility_parity(ref_trees[name], got).score
            dt_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(dt_ms)
            rp_scores.append(rp)
            ap_scores.append(ap)
            total_files += len(emitted)
            if emitted and got is not None:
                passed += 1
        total_s = max(time.perf_counter() - total_t0, 1e-9)
        per_host.append(
            {
                "host": host,
                "specs_total": len(specs),
                "specs_passed": passed,
                "mean_rp": round(sum(rp_scores) / len(rp_scores), 3),
                "mean_ap": round(sum(ap_scores) / len(ap_scores), 3),
                "mean_ms": round(sum(latencies_ms) / len(latencies_ms), 3),
                "p95_ms": round(_p95(latencies_ms), 3),
                "throughput_specs_per_s": round(len(specs) / total_s, 1),
                "files_emitted": total_files,
            }
        )

    return {
        "specs_dir": specs_dir.name,
        "specs_count": len(specs),
        "hosts": per_host,
    }


def format_markdown_report(summary: dict[str, Any], date_str: str) -> str:
    """Format benchmark summary into a reproducible markdown table."""
    lines = [
        f"# HostShift Multi-Host Benchmark Results ({date_str})",
        "",
        f"Fixed corpus: `{summary['specs_count']}` specs under `tasks/reference_specs/` "
        "(`validate_spec` + `emit` + simulated `widget_tree` render/accessibility parity).",
        "",
        "| Host | Passed | Mean RP | Mean AP | Mean (ms) | p95 (ms) | Throughput (specs/s) |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in summary["hosts"]:
        lines.append(
            f"| `{row['host']}` | {row['specs_passed']}/{row['specs_total']} | "
            f"{row['mean_rp']:.3f} | {row['mean_ap']:.3f} | "
            f"{row['mean_ms']:.3f} | {row['p95_ms']:.3f} | {row['throughput_specs_per_s']:.1f} |"
        )
    lines.append("")
    lines.append(f"Reproduce with: `python3 bench/run_bench.py --out results/{date_str}.md`")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run fixed-corpus HostShift host benchmark.")
    parser.add_argument(
        "--specs-dir",
        type=pathlib.Path,
        default=ROOT / "tasks" / "reference_specs",
        help="Directory of reference UISpec JSON files.",
    )
    parser.add_argument("--date", default="2026-12-11", help="Date label for Markdown report.")
    parser.add_argument("--out", type=pathlib.Path, default=None, help="Output Markdown path.")
    parser.add_argument(
        "--json", action="store_true", help="Print JSON summary instead of Markdown."
    )
    args = parser.parse_args(argv)

    summary = run_benchmark(args.specs_dir)
    md = format_markdown_report(summary, args.date)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(md, encoding="utf-8")
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
