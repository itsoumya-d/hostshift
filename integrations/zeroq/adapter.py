"""HostShift adapter calling zeroq through its public CLI and JSON envelope schema."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_VALID_HOSTS = {"web", "ios", "android", "flutter", "terminal"}


@dataclass(frozen=True)
class ZeroQConfig:
    """Configuration for the external zeroq public CLI and discovery endpoint."""

    cli_command: list[str] | None = None
    discovery_health_url: str | None = None
    topic_prefix: str = "hostshift.telemetry"
    frame_budget_ms: float = 16.0
    timeout_seconds: float = 10.0
    allow_fixture_cli: bool = False

    def __post_init__(self) -> None:
        if not self.topic_prefix or not self.topic_prefix.strip():
            raise ValueError("topic_prefix must be non-empty")
        if self.frame_budget_ms <= 0:
            raise ValueError("frame_budget_ms must be positive")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")


@dataclass(frozen=True)
class TelemetryBatchSummary:
    """Before/after verification, repair, and frame-budget partition counts."""

    total: int
    before_passed: int
    after_passed: int
    repaired_count: int
    frames_over_budget: int
    silver_count: int
    quarantine_count: int
    verify_before: dict[str, Any]
    repair_report: dict[str, Any]
    medallion_report: dict[str, Any]


class ZeroQTelemetryAdapter:
    """Serializes HostShift telemetry to zeroq envelopes and invokes zeroq CLI."""

    def __init__(self, config: ZeroQConfig | None = None) -> None:
        self.config = config or ZeroQConfig()

    def resolve_cli_command(self) -> list[str]:
        """Resolve the public zeroq CLI command without copying zeroq internals."""
        if self.config.cli_command is not None:
            if not self.config.cli_command:
                raise ValueError("cli_command must not be empty")
            cmd = list(self.config.cli_command)
            exe = cmd[0]
            script = cmd[1] if len(cmd) > 1 and cmd[1].endswith((".py", ".mjs", ".js")) else None
            if script and not Path(script).exists():
                raise FileNotFoundError(f"zeroq CLI script not found: {script}")
            if not Path(exe).exists() and shutil.which(exe) is None:
                raise FileNotFoundError(f"zeroq CLI executable not found: {exe}")
            return cmd

        env_cli = os.environ.get("ZEROQ_CLI")
        if env_cli:
            p = Path(env_cli)
            if not p.exists():
                raise FileNotFoundError(f"ZEROQ_CLI not found: {env_cli}")
            node = shutil.which("node")
            if not node:
                raise FileNotFoundError("node executable not found on PATH for ZEROQ_CLI")
            return [node, str(p)]

        repo_root = Path(__file__).resolve().parents[2]
        sibling_cli = repo_root.parent / "zeroq" / "bin" / "zeroq-cli.mjs"
        sibling_dist = repo_root.parent / "zeroq" / "dist" / "index.mjs"
        node = shutil.which("node")
        if sibling_cli.exists() and sibling_dist.exists() and node:
            return [node, str(sibling_cli)]

        if self.config.allow_fixture_cli:
            stub = Path(__file__).resolve().parent / "fixtures" / "mock_zeroq_cli.py"
            if not stub.exists():
                raise FileNotFoundError(f"Fixture CLI not found: {stub}")
            return [sys.executable, str(stub)]

        raise FileNotFoundError(
            "zeroq CLI not found. Set ZEROQ_CLI or pass cli_command / allow_fixture_cli=True."
        )

    def discovery_health(self) -> dict[str, Any]:
        """Query the optional zeroq Go discovery server /health endpoint."""
        if not self.config.discovery_health_url:
            raise ValueError("discovery_health_url is not configured")
        req = urllib.request.Request(self.config.discovery_health_url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {"status": "ok"}
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ConnectionError(f"Failed zeroq discovery health check: {exc}") from exc

    def to_envelopes(self, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert HostShift UI-parity and render-latency runs into zeroq Message dicts."""
        if not isinstance(events, list) or not events:
            raise ValueError("events must be a non-empty list of telemetry objects")

        envelopes: list[dict[str, Any]] = []
        for idx, ev in enumerate(events):
            if not isinstance(ev, dict):
                raise ValueError(f"event[{idx}] must be a JSON object")
            host = ev.get("host")
            run_id = ev.get("run_id")
            render_ms = ev.get("render_ms")
            if not isinstance(host, str) or host not in _VALID_HOSTS:
                raise ValueError(f"event[{idx}] has invalid host '{host}'")
            if not isinstance(run_id, str) or not run_id.strip():
                raise ValueError(f"event[{idx}] requires non-empty run_id")
            if (
                not isinstance(render_ms, (int, float))
                or isinstance(render_ms, bool)
                or render_ms < 0
            ):
                raise ValueError(f"event[{idx}] render_ms must be non-negative numeric")

            over_budget = float(render_ms) > self.config.frame_budget_ms
            topic = ev.get("topic") or f"{self.config.topic_prefix}.{host}"
            env: dict[str, Any] = {
                "id": f"hs-{run_id}",
                "topic": topic,
                "payload": {
                    "run_id": run_id,
                    "host": host,
                    "spec_id": ev.get("spec_id", "unknown"),
                    "render_ms": round(float(render_ms), 3),
                    "over_16ms_budget": over_budget,
                    "render_parity": ev.get("render_parity"),
                    "accessibility_parity": ev.get("accessibility_parity"),
                    "interaction_parity": ev.get("interaction_parity"),
                },
                "timestamp": ev.get("timestamp", 1764840000000 + idx),
                "seq": ev.get("seq") if "seq" in ev else idx,
                "priority": 1 if over_budget else 5,
                "retryCount": ev.get("retryCount", 0),
            }
            if "ttl" in ev and ev["ttl"] is not None:
                env["ttl"] = ev["ttl"]
            envelopes.append(env)
        return envelopes

    def _run_cli(
        self,
        subcmd: str,
        envelopes: list[dict[str, Any]],
        extra_args: list[str] | None = None,
        allow_exit_one: bool = False,
    ) -> dict[str, Any]:
        if not isinstance(envelopes, list) or not envelopes:
            raise ValueError("envelopes must be a non-empty list")
        cmd = self.resolve_cli_command()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_file = Path(tmp) / "envelopes.json"
            tmp_file.write_text(json.dumps(envelopes, indent=2), encoding="utf-8")
            full_cmd = [*cmd, subcmd, str(tmp_file), *(extra_args or [])]
            try:
                proc = subprocess.run(
                    full_cmd,
                    capture_output=True,
                    text=True,
                    timeout=self.config.timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError(
                    f"zeroq CLI '{subcmd}' timed out after {self.config.timeout_seconds}s"
                ) from exc

        ok_codes = (0, 1) if allow_exit_one else (0,)
        if proc.returncode not in ok_codes:
            raise RuntimeError(
                f"zeroq CLI '{subcmd}' exited {proc.returncode}: {proc.stderr.strip()}"
            )
        raw = proc.stdout.strip()
        if not raw:
            raise RuntimeError(f"zeroq CLI '{subcmd}' returned empty output")
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"zeroq CLI '{subcmd}' emitted invalid JSON: {exc}") from exc

    def verify_envelopes(self, envelopes: list[dict[str, Any]]) -> dict[str, Any]:
        """Run `zeroq verify` on serialized envelopes."""
        return self._run_cli("verify", envelopes, allow_exit_one=True)

    def repair_envelopes(
        self, envelopes: list[dict[str, Any]], dry_run: bool = True
    ) -> dict[str, Any]:
        """Run `zeroq repair` (--dry-run default) on envelopes."""
        args = ["--dry-run"] if dry_run else ["--write", "--yes"]
        return self._run_cli("repair", envelopes, extra_args=args, allow_exit_one=True)

    def partition_stream(
        self,
        envelopes: list[dict[str, Any]],
        key_field: str = "run_id",
        partition: str = "daily",
    ) -> dict[str, Any]:
        """Run `zeroq medallion` on envelopes to partition Bronze/Silver/Gold/Quarantine."""
        if not key_field or not key_field.strip():
            raise ValueError("key_field must be non-empty")
        if partition not in {"daily", "hourly"}:
            raise ValueError("partition must be 'daily' or 'hourly'")
        return self._run_cli(
            "medallion",
            envelopes,
            extra_args=["--key", key_field.strip(), "--partition", partition],
        )

    def process_telemetry(
        self, events: list[dict[str, Any]], partition: str = "daily"
    ) -> TelemetryBatchSummary:
        """Run HostShift -> zeroq verify -> repair -> medallion pipeline."""
        envelopes = self.to_envelopes(events)
        frames_over = sum(1 for env in envelopes if env["payload"]["over_16ms_budget"])

        before = self.verify_envelopes(envelopes)
        repair = self.repair_envelopes(envelopes, dry_run=True)

        repaired_envelopes = []
        for idx, item in enumerate(repair.get("results", [])):
            repaired_msg = item.get("message")
            repaired_envelopes.append(repaired_msg if repaired_msg else envelopes[idx])

        medallion = self.partition_stream(
            repaired_envelopes or envelopes,
            key_field="run_id",
            partition=partition,
        )
        return TelemetryBatchSummary(
            total=len(envelopes),
            before_passed=int(before.get("passed", 0)),
            after_passed=int(repair.get("passedCount", before.get("passed", 0))),
            repaired_count=int(repair.get("repairedCount", 0)),
            frames_over_budget=frames_over,
            silver_count=int(medallion.get("silver_count", 0)),
            quarantine_count=int(medallion.get("quarantine_count", 0)),
            verify_before=before,
            repair_report=repair,
            medallion_report=medallion,
        )
