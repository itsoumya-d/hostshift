"""Runtime staleness checks against ``watch/latest.json``."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path


def detect_settings(
    country: str | None = None,
    timezone_name: str | None = None,
) -> tuple[str, str]:
    """Resolve active country and timezone, defaulting to ``global`` and system tz."""
    resolved_country = (country or os.environ.get("HOSTSHIFT_COUNTRY") or "global").strip().lower()
    if timezone_name:
        resolved_tz = timezone_name.strip()
    elif os.environ.get("HOSTSHIFT_TZ"):
        resolved_tz = os.environ["HOSTSHIFT_TZ"].strip()
    elif os.environ.get("TZ"):
        resolved_tz = os.environ["TZ"].strip()
    else:
        tzinfo = datetime.now().astimezone().tzinfo
        resolved_tz = getattr(tzinfo, "key", None) or str(tzinfo) or "UTC"
    return resolved_country, resolved_tz


def check_staleness(
    watch_dir: Path | None = None,
    lock_path: Path | None = None,
    country: str | None = None,
    timezone_name: str | None = None,
) -> list[str]:
    """Return warning lines when pinned rules predate a recorded source change."""
    active_country, active_tz = detect_settings(country=country, timezone_name=timezone_name)
    root = Path(os.environ.get("HOSTSHIFT_WATCH_DIR", "")) if watch_dir is None else watch_dir
    if watch_dir is None and not os.environ.get("HOSTSHIFT_WATCH_DIR"):
        root = Path("watch")
    lock_file = (
        Path(os.environ.get("HOSTSHIFT_SOURCES_LOCK", "sources.lock.json"))
        if lock_path is None
        else lock_path
    )
    latest_path = root / "latest.json"
    if not latest_path.exists() or not lock_file.exists():
        return []

    latest_sources = json.loads(latest_path.read_text(encoding="utf-8")).get("sources", {})
    lock_sources = json.loads(lock_file.read_text(encoding="utf-8")).get("sources", [])
    warnings: list[str] = []
    for src in lock_sources:
        sid = str(src.get("id", ""))
        src_country = str(src.get("country", "global")).strip().lower()
        if active_country != "global" and src_country not in {active_country, "global"}:
            continue
        rules_updated = str(src.get("rules_updated", ""))
        latest_entry = latest_sources.get(sid)
        if not latest_entry:
            continue
        last_changed = str(latest_entry.get("last_changed", ""))
        if rules_updated and last_changed and rules_updated < last_changed:
            warnings.append(
                f"WARNING: source '{sid}' changed on {last_changed} "
                f"(rules_updated={rules_updated}, country={active_country}, tz={active_tz}). "
                f"Review {latest_entry.get('report_path') or 'watch/latest.json'}."
            )
    return warnings
