"""Offline unit and CLI tests for scripts/watch.py and hostshift.watch_status."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hostshift import runner  # noqa: E402
from hostshift.watch_status import check_staleness, detect_settings  # noqa: E402
from scripts import watch  # noqa: E402

FIXTURE_HTML = (ROOT / "tests" / "fixtures" / "source_page.html").read_text(encoding="utf-8")


def _write_lock(path: Path, sources: list[dict]) -> Path:
    path.write_text(json.dumps({"sources": sources}, indent=2), encoding="utf-8")
    return path


def _base_source(sha256: str | None = None, country: str = "global", rules_updated: str = "2026-12-26") -> dict:
    return {
        "id": "wcag-fixture",
        "topic": "wcag",
        "country": country,
        "source_url": "https://example.invalid/wcag",
        "rules_updated": rules_updated,
        "sha256": sha256,
    }


def test_unchanged_source_writes_nothing() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        base_hash = watch.hash_text(watch.strip_markup(FIXTURE_HTML))
        lock = _write_lock(tmp / "sources.lock.json", [_base_source(sha256=base_hash)])
        watch_dir = tmp / "watch"
        summary = watch.run_watch(lock, watch_dir, today="2026-12-26", fetcher=lambda _: FIXTURE_HTML)
        assert summary["unchanged"] == ["wcag-fixture"]
        assert summary["changed"] == []
        assert not (watch_dir / "wcag").exists()
        assert not (watch_dir / "latest.json").exists()


def test_one_line_change_writes_single_dated_file() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        old_text = watch.strip_markup(FIXTURE_HTML)
        base_hash = watch.hash_text(old_text)
        lock = _write_lock(tmp / "sources.lock.json", [_base_source(sha256=base_hash)])
        watch_dir = tmp / "watch"
        snap = watch_dir / ".snapshots" / "wcag-fixture.txt"
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_text(old_text, encoding="utf-8")

        changed_html = FIXTURE_HTML.replace("44x44 pt", "48x48 dp")
        summary = watch.run_watch(lock, watch_dir, today="2026-12-26", fetcher=lambda _: changed_html)
        assert summary["changed"] == ["wcag-fixture"]
        dated_files = list((watch_dir / "wcag").glob("*.json"))
        assert len(dated_files) == 1
        assert dated_files[0].name == "2026-12-26.json"
        report = json.loads(dated_files[0].read_text(encoding="utf-8"))
        assert report["old_hash"] == base_hash
        assert report["new_hash"] != base_hash
        assert any("48x48 dp" in line for line in report["changed_lines"])
        latest = json.loads((watch_dir / "latest.json").read_text(encoding="utf-8"))
        assert latest["sources"]["wcag-fixture"]["last_changed"] == "2026-12-26"
        # Lockfile must never be mutated automatically
        lock_after = json.loads(lock.read_text(encoding="utf-8"))
        assert lock_after["sources"][0]["sha256"] == base_hash


def test_markup_only_change_does_not_trigger_diff() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        base_hash = watch.hash_text(watch.strip_markup(FIXTURE_HTML))
        lock = _write_lock(tmp / "sources.lock.json", [_base_source(sha256=base_hash)])
        noisy_html = FIXTURE_HTML.replace("window.timestamp = 12345;", "window.timestamp = 99999;").replace(
            "<p>", '<p class="updated">'
        )
        summary = watch.run_watch(lock, tmp / "watch", today="2026-12-26", fetcher=lambda _: noisy_html)
        assert summary["unchanged"] == ["wcag-fixture"]
        assert summary["changed"] == []


def test_fetch_failure_never_exits_nonzero() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        lock = _write_lock(
            tmp / "sources.lock.json",
            [
                _base_source(sha256="abc"),
                {
                    "id": "http-err",
                    "topic": "textual",
                    "country": "global",
                    "source_url": "https://example.invalid/403",
                    "rules_updated": "2026-12-26",
                    "sha256": "def",
                },
            ],
        )

        def fail_fetch(url: str) -> str:
            if "403" in url:
                raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
            raise TimeoutError("timed out")

        summary = watch.run_watch(lock, tmp / "watch", today="2026-12-26", fetcher=fail_fetch)
        assert len(summary["errors"]) == 2
        assert summary["changed"] == []
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = watch.main(["--lock", str(tmp / "missing.json"), "--watch-dir", str(tmp / "watch")])
        assert rc == 0


def test_missing_lockfile_returns_zero() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        summary = watch.run_watch(tmp / "nope.json", tmp / "watch", today="2026-12-26")
        assert summary["changed"] == []
        assert summary["errors"][0]["error"] == "missing"


def test_unseeded_source_initializes_latest_without_change_file() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        lock = _write_lock(tmp / "sources.lock.json", [_base_source(sha256=None)])
        watch_dir = tmp / "watch"
        summary = watch.run_watch(lock, watch_dir, today="2026-12-26", fetcher=lambda _: FIXTURE_HTML)
        assert summary["seeded"] == ["wcag-fixture"]
        assert not (watch_dir / "wcag").exists()
        assert (watch_dir / "latest.json").exists()


def test_staleness_warning_when_rules_older_than_latest_change() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        lock = _write_lock(tmp / "sources.lock.json", [_base_source(sha256="a", rules_updated="2026-12-01")])
        watch_dir = tmp / "watch"
        watch_dir.mkdir(parents=True, exist_ok=True)
        (watch_dir / "latest.json").write_text(
            json.dumps(
                {
                    "updated_at": "2026-12-26",
                    "sources": {
                        "wcag-fixture": {
                            "topic": "wcag",
                            "country": "global",
                            "last_changed": "2026-12-26",
                            "report_path": "watch/wcag/2026-12-26.json",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        warnings = check_staleness(watch_dir, lock, country="in", timezone_name="Asia/Kolkata")
        assert len(warnings) == 1
        assert "wcag-fixture" in warnings[0]
        assert "2026-12-26" in warnings[0]
        assert "Asia/Kolkata" in warnings[0]


def test_staleness_silent_when_rules_current_or_missing_latest() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        lock = _write_lock(tmp / "sources.lock.json", [_base_source(sha256="a", rules_updated="2026-12-26")])
        assert check_staleness(tmp / "watch", lock) == []
        watch_dir = tmp / "watch"
        watch_dir.mkdir(parents=True, exist_ok=True)
        (watch_dir / "latest.json").write_text(
            json.dumps({"updated_at": "2026-12-26", "sources": {"wcag-fixture": {"last_changed": "2026-12-26"}}}),
            encoding="utf-8",
        )
        assert check_staleness(watch_dir, lock) == []


def test_country_filter_and_system_timezone_default() -> None:
    old_env = {k: os.environ.get(k) for k in ("HOSTSHIFT_COUNTRY", "HOSTSHIFT_TZ", "TZ")}
    try:
        os.environ["HOSTSHIFT_COUNTRY"] = "nz"
        os.environ.pop("HOSTSHIFT_TZ", None)
        os.environ.pop("TZ", None)
        country, tz = detect_settings()
        assert country == "nz"
        assert tz
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        lock = _write_lock(tmp / "sources.lock.json", [_base_source(sha256="a", country="us", rules_updated="2026-12-01")])
        watch_dir = tmp / "watch"
        watch_dir.mkdir(parents=True, exist_ok=True)
        (watch_dir / "latest.json").write_text(
            json.dumps({"updated_at": "2026-12-26", "sources": {"wcag-fixture": {"last_changed": "2026-12-26"}}}),
            encoding="utf-8",
        )
        assert check_staleness(watch_dir, lock, country="in") == []
        assert len(check_staleness(watch_dir, lock, country="us")) == 1


def test_runner_hosts_warns_on_stale_rules() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        lock = _write_lock(tmp / "sources.lock.json", [_base_source(sha256="a", rules_updated="2026-12-01")])
        watch_dir = tmp / "watch"
        watch_dir.mkdir(parents=True, exist_ok=True)
        (watch_dir / "latest.json").write_text(
            json.dumps({"updated_at": "2026-12-26", "sources": {"wcag-fixture": {"last_changed": "2026-12-26"}}}),
            encoding="utf-8",
        )
        old_watch = os.environ.get("HOSTSHIFT_WATCH_DIR")
        old_lock = os.environ.get("HOSTSHIFT_SOURCES_LOCK")
        os.environ["HOSTSHIFT_WATCH_DIR"] = str(watch_dir)
        os.environ["HOSTSHIFT_SOURCES_LOCK"] = str(lock)
        try:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = runner.main(["hosts"])
            assert rc == 0
            assert "WARNING: source 'wcag-fixture'" in err.getvalue()
        finally:
            if old_watch is None:
                os.environ.pop("HOSTSHIFT_WATCH_DIR", None)
            else:
                os.environ["HOSTSHIFT_WATCH_DIR"] = old_watch
            if old_lock is None:
                os.environ.pop("HOSTSHIFT_SOURCES_LOCK", None)
            else:
                os.environ["HOSTSHIFT_SOURCES_LOCK"] = old_lock


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"  PASS  {fn.__name__}")
    print(f"\n{len(fns)}/{len(fns)} passed")
