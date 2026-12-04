#!/usr/bin/env python3
"""Fixture CLI implementing the public zeroq-cli.mjs JSON stdout/exit contract."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

TOPIC_RE = re.compile(r"^[a-zA-Z0-9_\-.]+$")
PASSING_THRESHOLD = 85


def _verify_one(msg: dict[str, Any]) -> dict[str, Any]:
    score = 0
    violations: list[dict[str, Any]] = []

    has_id = isinstance(msg.get("id"), str) and bool(msg["id"].strip())
    has_topic = isinstance(msg.get("topic"), str) and bool(msg["topic"].strip())
    ts = msg.get("timestamp")
    has_ts = isinstance(ts, (int, float)) and not isinstance(ts, bool) and ts > 0
    if has_id and has_topic and has_ts:
        score += 25
    else:
        violations.append({
            "check_id": "envelope_structure",
            "name": "Envelope Header and Required Fields",
            "weight": 25,
            "mechanical": True,
            "reason": "Missing or invalid id, topic, or timestamp.",
        })

    topic = str(msg.get("topic") or "").strip()
    if topic and TOPIC_RE.match(topic):
        score += 25
    else:
        violations.append({
            "check_id": "topic_format",
            "name": "Topic Naming Convention",
            "weight": 25,
            "mechanical": False,
            "reason": f"Topic '{topic}' does not conform to valid namespace characters.",
        })

    if msg.get("payload") is not None:
        score += 25
    else:
        violations.append({
            "check_id": "payload_integrity",
            "name": "Payload Integrity",
            "weight": 25,
            "mechanical": False,
            "reason": "Payload is null or undefined.",
        })

    ttl = msg.get("ttl")
    if isinstance(ttl, (int, float)) and not isinstance(ttl, bool) and ttl >= 0:
        score += 15
    else:
        violations.append({
            "check_id": "ttl_bounds",
            "name": "Time-To-Live (TTL) Validity",
            "weight": 15,
            "mechanical": True,
            "reason": f"TTL '{ttl}' must be a non-negative integer.",
        })

    retry = msg.get("retryCount")
    seq = msg.get("seq")
    valid_retry = isinstance(retry, (int, float)) and not isinstance(retry, bool) and retry >= 0
    valid_seq = isinstance(seq, (int, float)) and not isinstance(seq, bool)
    if valid_retry and valid_seq:
        score += 10
    else:
        violations.append({
            "check_id": "header_types",
            "name": "Headers & Retry Metadata",
            "weight": 10,
            "mechanical": True,
            "reason": "retryCount and seq must be non-negative integers.",
        })

    return {
        "score": score,
        "passing_threshold": PASSING_THRESHOLD,
        "passed": score >= PASSING_THRESHOLD,
        "violations": violations,
    }


def _repair_one(msg: dict[str, Any]) -> dict[str, Any]:
    cur = json.loads(json.dumps(msg))
    initial = _verify_one(cur)
    repairs: list[str] = []
    if not initial["passed"]:
        for vio in initial["violations"]:
            if not vio["mechanical"]:
                continue
            cid = vio["check_id"]
            if cid == "envelope_structure":
                if not cur.get("id"):
                    cur["id"] = "zeroq_repaired"
                    repairs.append("generated_missing_id")
                if not isinstance(cur.get("timestamp"), (int, float)) or cur["timestamp"] <= 0:
                    cur["timestamp"] = 1764840000000
                    repairs.append("set_current_timestamp")
            elif cid == "ttl_bounds":
                cur["ttl"] = 60000
                repairs.append("defaulted_missing_ttl")
            elif cid == "header_types":
                rc = cur.get("retryCount")
                if not isinstance(rc, (int, float)) or isinstance(rc, bool) or rc < 0:
                    cur["retryCount"] = 0
                    repairs.append("reset_negative_retryCount")
                sq = cur.get("seq")
                if not isinstance(sq, (int, float)) or isinstance(sq, bool):
                    cur["seq"] = 0
                    repairs.append("initialized_seq_to_zero")
    final = _verify_one(cur)
    status = "passed" if not repairs and final["passed"] else "repaired"
    if not final["passed"]:
        status = "unresolved_non_mechanical"
    return {
        "rounds": 1,
        "initial_score": initial["score"],
        "final_score": final["score"],
        "passed": final["passed"],
        "message": cur,
        "rounds_log": [{"round": 1, "score": final["score"], "status": status, "repairs": repairs}],
        "unresolved": final["violations"],
    }


def _medallion(data: list[dict[str, Any]], key: str, partition: str) -> dict[str, Any]:
    silver: list[dict[str, Any]] = []
    gold: list[dict[str, Any]] = []
    quarantine: list[dict[str, Any]] = []
    for idx, msg in enumerate(data):
        payload = msg.get("payload")
        ts = int(msg.get("timestamp") or 0)
        dt = datetime.fromtimestamp(ts / 1000.0, tz=UTC)
        pkey = dt.strftime("%Y-%m-%dT%H:00:00Z" if partition == "hourly" else "%Y-%m-%d")
        if not isinstance(payload, dict) or not payload.get(key):
            quarantine.append({
                "message_id": str(msg.get("id") or f"idx_{idx}"),
                "reason": f"Missing business key '{key}' in object payload.",
                "timestamp": ts,
                "raw_payload": payload,
            })
            continue
        bkey = str(payload[key])
        raw_payload = json.dumps(payload, sort_keys=True).encode("utf-8")
        digest = hashlib.sha256(raw_payload).hexdigest()[:16]
        silver.append({
            "_record_id": str(msg.get("id") or f"idx_{idx}"),
            "_business_key": bkey,
            "_partition_key": pkey,
            "_processed_at": ts,
            "data": payload,
        })
        gold.append({
            "_surrogate_key": f"{bkey}_v1",
            "_business_key": bkey,
            "_effective_from": dt.isoformat().replace("+00:00", "Z"),
            "_effective_to": None,
            "_is_current": True,
            "_version": 1,
            "_state_hash": digest,
            "data": payload,
        })
    return {
        "bronze_count": len(data),
        "silver_count": len(silver),
        "gold_scd2_count": len(gold),
        "quarantine_count": len(quarantine),
        "result": {
            "bronze_count": len(data),
            "silver_records": silver,
            "gold_scd2_records": gold,
            "quarantine_records": quarantine,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mock_zeroq_cli")
    parser.add_argument("cmd", choices=["verify", "repair", "medallion"])
    parser.add_argument("target")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--key", default="")
    parser.add_argument("--partition", default="daily")
    args = parser.parse_args(argv)

    p = Path(args.target)
    if not p.exists():
        print(f"Error: file not found: {args.target}", file=sys.stderr)
        return 1
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        print("Error: input JSON must be a non-empty array of message envelopes", file=sys.stderr)
        return 1

    if args.cmd == "verify":
        results = [{"index": i, **_verify_one(m)} for i, m in enumerate(data)]
        passed = sum(1 for r in results if r["passed"])
        out = {
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "minScore": min(r["score"] for r in results),
            "results": results,
        }
        print(json.dumps(out, indent=2))
        return 0 if passed == len(results) else 1

    if args.cmd == "repair":
        outcomes = [{"index": i, **_repair_one(m)} for i, m in enumerate(data)]
        repaired_msgs = [o["message"] for o in outcomes]
        should_write = args.write and args.yes and not args.dry_run
        if should_write:
            p.write_text(json.dumps(repaired_msgs, indent=2) + "\n", encoding="utf-8")
        passed = sum(1 for o in outcomes if o["passed"])
        repaired = sum(1 for o in outcomes if o["rounds_log"][0]["repairs"])
        out = {
            "dryRun": not should_write,
            "wrote": should_write,
            "total": len(outcomes),
            "repairedCount": repaired,
            "passedCount": passed,
            "results": [
                {
                    "index": o["index"],
                    "initial_score": o["initial_score"],
                    "final_score": o["final_score"],
                    "passed": o["passed"],
                    "rounds_log": o["rounds_log"],
                    "unresolved": o["unresolved"],
                }
                for o in outcomes
            ],
        }
        print(json.dumps(out, indent=2))
        return 0 if passed == len(outcomes) else 1

    if not args.key.strip():
        print("Error: medallion requires --key <businessKeyField>", file=sys.stderr)
        return 1
    out = _medallion(data, args.key.strip(), args.partition)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
