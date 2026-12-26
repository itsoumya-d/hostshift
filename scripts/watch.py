"""Daily watcher for HostShift's pinned official platform/accessibility sources.

Fetches each ``source_url`` in ``sources.lock.json``, strips HTML markup, hashes
normalized visible text, and records dated diff files ONLY when text changed.
Never modifies ``sources.lock.json`` or any rule file, and always exits 0 so
transient network/HTTP failures never turn the daily workflow red.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import sys
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path

SKIP_TAGS = frozenset({"script", "style", "noscript", "svg", "template"})
DEFAULT_TIMEOUT = 15.0
MAX_DIFF_LINES = 80


class _TextExtractor(HTMLParser):
    """Minimal stdlib HTML-to-text stripper ignoring non-content tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in SKIP_TAGS:
            self._skip_depth += 1
        elif t in {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(data)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        lines = (" ".join(line.split()) for line in raw.splitlines())
        return "\n".join(line for line in lines if line)


def strip_markup(raw_html: str) -> str:
    """Return normalized visible text from an HTML document."""
    parser = _TextExtractor()
    parser.feed(raw_html)
    parser.close()
    return parser.get_text()


def hash_text(text: str) -> str:
    """Return SHA-256 hex digest for UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def diff_lines(old_text: str, new_text: str, max_lines: int = MAX_DIFF_LINES) -> list[str]:
    """Return changed unified-diff lines capped at ``max_lines``."""
    raw = difflib.unified_diff(
        old_text.splitlines(),
        new_text.splitlines(),
        fromfile="before",
        tofile="after",
        lineterm="",
        n=0,
    )
    changed = [line for line in raw if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))]
    return changed[:max_lines]


def fetch_url(url: str, timeout: float = DEFAULT_TIMEOUT) -> str:
    """Fetch a remote page body decoded as UTF-8 with replacement."""
    req = urllib.request.Request(url, headers={"User-Agent": "hostshift-source-watch/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_watch(
    lock_path: Path,
    watch_dir: Path,
    today: str | None = None,
    fetcher: Callable[[str], str] | None = None,
) -> dict:
    """Check all sources in ``lock_path``; write change reports only on text diff."""
    day = today or datetime.now(UTC).date().isoformat()
    fetch = fetcher or fetch_url
    summary: dict = {"date": day, "changed": [], "unchanged": [], "seeded": [], "errors": []}

    if not lock_path.exists():
        summary["errors"].append({"id": "lockfile", "url": str(lock_path), "error": "missing"})
        return summary

    lock = _load_json(lock_path, {"sources": []})
    latest_path = watch_dir / "latest.json"
    latest = _load_json(latest_path, {"updated_at": day, "sources": {}})
    latest_sources: dict = latest.setdefault("sources", {})
    latest_dirty = False

    for src in lock.get("sources", []):
        sid = str(src["id"])
        topic = str(src.get("topic") or sid)
        country = str(src.get("country") or "global")
        url = str(src["source_url"])
        try:
            body = fetch(url)
        except Exception as exc:
            summary["errors"].append({"id": sid, "url": url, "error": f"{type(exc).__name__}: {exc}"})
            continue

        clean = strip_markup(body)
        new_hash = hash_text(clean)
        entry = latest_sources.get(sid) or {}
        old_hash = entry.get("sha256") or src.get("sha256")
        snap_path = watch_dir / ".snapshots" / f"{sid}.txt"

        if not old_hash:
            latest_sources[sid] = {
                "topic": topic,
                "country": country,
                "url": url,
                "sha256": new_hash,
                "last_changed": day,
                "report_path": "",
            }
            snap_path.parent.mkdir(parents=True, exist_ok=True)
            snap_path.write_text(clean, encoding="utf-8")
            latest_dirty = True
            summary["seeded"].append(sid)
            continue

        if new_hash == old_hash:
            summary["unchanged"].append(sid)
            continue

        old_text = snap_path.read_text(encoding="utf-8") if snap_path.exists() else ""
        changes = diff_lines(old_text, clean) if old_text else []
        report_rel = f"{topic}/{day}.json"
        _write_json(
            watch_dir / report_rel,
            {
                "id": sid,
                "topic": topic,
                "country": country,
                "url": url,
                "old_hash": old_hash,
                "new_hash": new_hash,
                "changed_at": day,
                "changed_lines": changes,
            },
        )
        snap_path.parent.mkdir(parents=True, exist_ok=True)
        snap_path.write_text(clean, encoding="utf-8")
        latest_sources[sid] = {
            "topic": topic,
            "country": country,
            "url": url,
            "sha256": new_hash,
            "last_changed": day,
            "report_path": f"watch/{report_rel}",
        }
        latest_dirty = True
        summary["changed"].append(sid)

    if latest_dirty:
        latest["updated_at"] = day
        _write_json(latest_path, latest)
    return summary


def _format_summary(summary: dict) -> str:
    lines = [f"Source watch ({summary['date']}):"]
    lines.append(f"  changed:   {', '.join(summary['changed']) or 'none'}")
    lines.append(f"  unchanged: {', '.join(summary['unchanged']) or 'none'}")
    if summary["seeded"]:
        lines.append(f"  seeded:    {', '.join(summary['seeded'])}")
    if summary["errors"]:
        lines.append("  errors (retried tomorrow, exit 0):")
        for err in summary["errors"]:
            lines.append(f"    - {err['id']} ({err['url']}): {err['error']}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Daily watch for HostShift official sources.")
    ap.add_argument("--lock", default="sources.lock.json", help="path to sources.lock.json")
    ap.add_argument("--watch-dir", default="watch", help="directory for watch reports")
    ap.add_argument("--today", default=None, help="override YYYY-MM-DD for tests")
    args = ap.parse_args(argv)
    try:
        summary = run_watch(Path(args.lock), Path(args.watch_dir), today=args.today)
    except Exception as exc:
        summary = {
            "date": args.today or datetime.now(UTC).date().isoformat(),
            "changed": [],
            "unchanged": [],
            "seeded": [],
            "errors": [{"id": "watch", "url": args.lock, "error": f"{type(exc).__name__}: {exc}"}],
        }
    text = _format_summary(summary)
    print(text, end="")
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
