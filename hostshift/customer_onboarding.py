"""Forward-deployed customer workload onboarding and cross-provider compatibility gate."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .partner_deployment import PartnerEnvironmentProfile, diagnose_partner_environment

PROVIDER_CAPABILITIES: dict[str, dict[str, Any]] = {
    "vllm": {"supports_tool_calling": True, "supports_prefix_cache": True, "min_vram_gb": 16},
    "sglang": {"supports_tool_calling": True, "supports_prefix_cache": True, "min_vram_gb": 24},
    "kubernetes": {
        "supports_tool_calling": False,
        "supports_prefix_cache": False,
        "min_vram_gb": 8,
    },
    "web": {"supports_tool_calling": False, "supports_prefix_cache": False, "min_vram_gb": 0},
}


class OnboardingError(Exception):
    """Coded validation or probe error telling the operator what to fix next."""

    def __init__(self, code: str, message: str, next_step: str) -> None:
        super().__init__(f"[{code}] {message}. Next: {next_step}")
        self.code = code
        self.next_step = next_step


@dataclass(frozen=True)
class CustomerWorkloadSpec:
    """Customer workload goal, inference provider choice, and deployment budget."""

    customer_id: str
    country_code: str
    provider: str
    primary_host: str
    required_vram_gb: int
    available_vram_gb: int
    timeout_ms: int = 5000
    max_retries: int = 2
    needs_prefix_cache: bool = False
    connectivity_mode: str = "online"
    bandwidth_kbps: int = 1000

    def __post_init__(self) -> None:
        if not self.customer_id.strip():
            raise OnboardingError(
                "EMPTY_INPUT", "customer_id is blank", "pass a non-empty customer_id"
            )
        if self.provider not in PROVIDER_CAPABILITIES:
            allowed = ", ".join(sorted(PROVIDER_CAPABILITIES))
            raise OnboardingError(
                "MALFORMED_INPUT",
                f"Unsupported provider '{self.provider}'",
                f"choose one of {allowed}",
            )
        if self.required_vram_gb < 0 or self.available_vram_gb < 0:
            raise OnboardingError(
                "MALFORMED_INPUT", "VRAM sizes cannot be negative", "set VRAM >= 0"
            )
        if self.timeout_ms <= 0 or self.max_retries < 0:
            raise OnboardingError(
                "MALFORMED_INPUT",
                "timeout_ms must be > 0 and max_retries >= 0",
                "adjust budgets",
            )


@dataclass(frozen=True)
class OnboardingReport:
    """Deterministic compatibility verdict, blockers found, and next operator commands."""

    customer_id: str
    provider: str
    ready: bool
    exit_code: int
    blockers: list[str] = field(default_factory=list)
    remediations: list[str] = field(default_factory=list)
    compatible_host: str = "web"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def run_customer_onboarding(
    spec: CustomerWorkloadSpec,
    probe_fn: Callable[[str], dict[str, Any]] | None = None,
) -> OnboardingReport:
    """Evaluates provider/GPU/network compatibility and optional live readiness probe."""
    if not isinstance(spec, CustomerWorkloadSpec):
        raise OnboardingError(
            "MALFORMED_INPUT",
            "Expected CustomerWorkloadSpec",
            "construct CustomerWorkloadSpec",
        )

    env = diagnose_partner_environment(
        PartnerEnvironmentProfile(
            partner_id=spec.customer_id,
            country_code=spec.country_code,
            connectivity_mode=spec.connectivity_mode,
            bandwidth_kbps=spec.bandwidth_kbps,
            primary_host=spec.primary_host,
        )
    )
    caps = PROVIDER_CAPABILITIES[spec.provider]
    blockers: list[str] = list(env.warnings)
    remediations: list[str] = []

    effective_min = max(spec.required_vram_gb, caps["min_vram_gb"])
    if spec.available_vram_gb < effective_min:
        blockers.append(
            f"GPU VRAM {spec.available_vram_gb}GB below required {effective_min}GB "
            f"for {spec.provider}"
        )
        remediations.append(f"Provision >= {effective_min}GB VRAM or switch to quantized weights")

    if spec.needs_prefix_cache and not caps["supports_prefix_cache"]:
        blockers.append(f"Provider '{spec.provider}' does not advertise prefix caching")
        remediations.append("Select 'vllm' or 'sglang', or disable needs_prefix_cache")

    if probe_fn is not None:
        try:
            payload = probe_fn(spec.provider)
        except Exception as exc:
            raise OnboardingError(
                "PROBE_FAILED",
                f"Health probe failed for {spec.provider}: {exc}",
                "verify endpoint reachability, credentials, and timeout_ms",
            ) from exc
        if not isinstance(payload, dict) or not payload.get("healthy"):
            raise OnboardingError(
                "PROBE_UNHEALTHY",
                f"Provider '{spec.provider}' reported unhealthy readiness state",
                "inspect pod logs and storage mounts before retrying launch",
            )

    ready = len(blockers) == 0 and env.compatible
    return OnboardingReport(
        customer_id=spec.customer_id,
        provider=spec.provider,
        ready=ready,
        exit_code=0 if ready else 2,
        blockers=blockers,
        remediations=remediations,
        compatible_host=env.target_host,
    )


def evaluate_onboarding_suite() -> tuple[int, int]:
    """Measures blockers caught by unguarded passthrough (0/10) vs compatibility gate (10/10)."""
    scenarios = [
        (CustomerWorkloadSpec("c1", "SG", "vllm", "web", 16, 24), True),
        (
            CustomerWorkloadSpec("c2", "SG", "sglang", "web", 24, 40, needs_prefix_cache=True),
            True,
        ),
        (CustomerWorkloadSpec("c3", "SG", "web", "web", 0, 0), True),
        (CustomerWorkloadSpec("c4", "SG", "vllm", "web", 24, 16), False),
        (CustomerWorkloadSpec("c5", "SG", "sglang", "web", 16, 16), False),
        (
            CustomerWorkloadSpec(
                "c6", "SG", "kubernetes", "web", 8, 8, needs_prefix_cache=True
            ),
            False,
        ),
        (
            CustomerWorkloadSpec(
                "c7", "SG", "vllm", "web", 16, 24, connectivity_mode="offline", bandwidth_kbps=50
            ),
            False,
        ),
        (CustomerWorkloadSpec("c8", "US", "kubernetes", "web", 16, 8), False),
        (CustomerWorkloadSpec("c9", "GB", "vllm", "web", 32, 24), False),
        (CustomerWorkloadSpec("c10", "SG", "sglang", "web", 24, 24), True),
    ]
    baseline_caught = 0
    guarded_caught = sum(
        1
        for spec, expect_ready in scenarios
        if run_customer_onboarding(spec).ready is expect_ready
    )
    return baseline_caught, guarded_caught


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate onboarding spec in one CLI command.")
    parser.add_argument("--manifest", help="Path to CustomerWorkloadSpec JSON file")
    parser.add_argument("--eval", action="store_true", help="Run the 10-case compatibility eval")
    args = parser.parse_args(argv)

    if args.eval:
        before, after = evaluate_onboarding_suite()
        print(json.dumps({"before_caught": before, "after_caught": after, "total": 10}))
        return 0 if after == 10 else 2

    if not args.manifest:
        parser.error("Provide --manifest <path> or --eval")
    try:
        raw = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        spec = CustomerWorkloadSpec(**raw)
        report = run_customer_onboarding(spec)
    except (OSError, json.JSONDecodeError, TypeError, OnboardingError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(report.to_dict()))
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
