"""Tests for fixed-corpus HostShift benchmark runner (standalone + pytest compatible)."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.run_bench import format_markdown_report, main, run_benchmark  # noqa: E402
from hostshift.render import HOSTS, RenderError  # noqa: E402


def test_bench_normal_corpus_all_hosts() -> None:
    specs_dir = ROOT / "tasks" / "reference_specs"
    summary = run_benchmark(specs_dir)
    assert summary["specs_count"] >= 90
    assert [row["host"] for row in summary["hosts"]] == list(HOSTS)
    for row in summary["hosts"]:
        assert row["specs_passed"] == summary["specs_count"]
        assert 0.0 <= row["mean_rp"] <= 1.0
        assert 0.0 <= row["mean_ap"] <= 1.0
        assert row["mean_ms"] >= 0.0 and row["throughput_specs_per_s"] > 0.0


def test_bench_missing_or_empty_dir_fails_clearly() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        empty = pathlib.Path(tmp) / "empty"
        empty.mkdir()
        try:
            run_benchmark(empty)
            raise AssertionError("expected ValueError for empty dir")
        except ValueError as exc:
            assert "no .json spec files" in str(exc)

        try:
            run_benchmark(pathlib.Path(tmp) / "nonexistent")
            raise AssertionError("expected FileNotFoundError for missing dir")
        except FileNotFoundError:
            pass


def test_bench_malformed_spec_rejected() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = pathlib.Path(tmp)
        (d / "broken.json").write_text("{not-valid-json", encoding="utf-8")
        try:
            run_benchmark(d)
            raise AssertionError("expected ValueError for malformed JSON")
        except ValueError as exc:
            assert "malformed JSON" in str(exc)


def test_bench_unknown_host_boundary_rejected() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = pathlib.Path(tmp)
        sample = json.loads((ROOT / "tasks" / "reference_specs" / "form-001.json").read_text())
        (d / "form-001.json").write_text(json.dumps(sample), encoding="utf-8")
        try:
            run_benchmark(d, hosts=("web", "unknown_host"))
            raise AssertionError("expected RenderError for unknown host")
        except RenderError:
            pass


def test_bench_cli_writes_markdown_and_deterministic_parity() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = pathlib.Path(tmp)
        for name in ("form-001.json", "list-001.json"):
            content = (ROOT / "tasks" / "reference_specs" / name).read_text(encoding="utf-8")
            (d / name).write_text(content, encoding="utf-8")
        out_md = d / "out.md"
        rc = main(["--specs-dir", str(d), "--date", "2026-12-11", "--out", str(out_md)])
        assert rc == 0 and out_md.is_file()
        text = out_md.read_text(encoding="utf-8")
        assert "| `web` |" in text and "| `tui` |" in text

        first = format_markdown_report(run_benchmark(d), "2026-12-11")
        second = format_markdown_report(run_benchmark(d), "2026-12-11")
        assert len(first.splitlines()) == len(second.splitlines())


def _run_all() -> int:
    tests = [
        test_bench_normal_corpus_all_hosts,
        test_bench_missing_or_empty_dir_fails_clearly,
        test_bench_malformed_spec_rejected,
        test_bench_unknown_host_boundary_rejected,
        test_bench_cli_writes_markdown_and_deterministic_parity,
    ]
    for fn in tests:
        fn()
        print(f"  PASS {fn.__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_run_all())
