"""Forward-deployed partner systems diagnosis and platform adaptation engine.

Diagnoses field connectivity, low-bandwidth constraints, host runtimes, and localized
data schemas across multi-country partner deployments (NGOs, field operations, and sites).
"""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
from typing import Any

VALID_CONNECTIVITY_MODES = {"online", "intermittent", "offline"}
VALID_HOST_PLATFORMS = {"web", "flutter", "android", "ios", "terminal"}


class PartnerDeploymentError(ValueError):
    """Raised when partner environment configuration or schema constraints are invalid."""


@dataclass(frozen=True)
class PartnerEnvironmentProfile:
    """Deployment profile representing partner infrastructure and connectivity."""

    partner_id: str
    country_code: str
    connectivity_mode: str = "online"
    bandwidth_kbps: int = 1000
    primary_host: str = "web"
    locales: list[str] = field(default_factory=lambda: ["en"])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DeploymentDiagnosticReport:
    """Outcome of partner environment diagnostic evaluation."""

    partner_id: str
    compatible: bool
    target_host: str
    offline_ready: bool
    buffer_capacity: int
    applied_rules: list[str]
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def diagnose_partner_environment(profile: PartnerEnvironmentProfile) -> DeploymentDiagnosticReport:
    """Evaluates partner environment constraints and calculates deployment buffer capacity."""
    if not profile.partner_id or not profile.partner_id.strip():
        raise PartnerDeploymentError("partner_id cannot be empty")
    if not profile.country_code or len(profile.country_code.strip()) not in (2, 3):
        raise PartnerDeploymentError(f"Invalid country_code: {profile.country_code}")
    if profile.connectivity_mode not in VALID_CONNECTIVITY_MODES:
        modes = sorted(VALID_CONNECTIVITY_MODES)
        raise PartnerDeploymentError(
            f"Invalid connectivity_mode '{profile.connectivity_mode}'. Must be one of {modes}"
        )
    if profile.primary_host not in VALID_HOST_PLATFORMS:
        hosts = sorted(VALID_HOST_PLATFORMS)
        raise PartnerDeploymentError(
            f"Unsupported primary_host '{profile.primary_host}'. Must be one of {hosts}"
        )
    if profile.bandwidth_kbps <= 0:
        raise PartnerDeploymentError(
            f"bandwidth_kbps must be positive, got {profile.bandwidth_kbps}"
        )

    applied_rules: list[str] = []
    warnings: list[str] = []

    offline_ready = profile.connectivity_mode in {"intermittent", "offline"}
    if offline_ready:
        buffer_capacity = 500 if profile.connectivity_mode == "offline" else 100
        applied_rules.append("enforce_offline_action_buffering")
    else:
        buffer_capacity = 0

    if profile.bandwidth_kbps <= 100:
        applied_rules.append("low_bandwidth_asset_compression")
        warnings.append(
            f"Severely constrained bandwidth ({profile.bandwidth_kbps} kbps): rich media stripped"
        )

    if len(profile.locales) > 1:
        applied_rules.append("multi_locale_resource_bundling")

    return DeploymentDiagnosticReport(
        partner_id=profile.partner_id,
        compatible=True,
        target_host=profile.primary_host,
        offline_ready=offline_ready,
        buffer_capacity=buffer_capacity,
        applied_rules=applied_rules,
        warnings=warnings,
    )


def adapt_uispec_for_partner(
    uispec: dict[str, Any],
    profile: PartnerEnvironmentProfile,
) -> dict[str, Any]:
    """Adapts a HostShift UI specification for partner bandwidth and connectivity limits."""
    diag = diagnose_partner_environment(profile)
    adapted = copy.deepcopy(uispec)

    meta = adapted.setdefault("metadata", {})
    meta["partner_id"] = profile.partner_id
    meta["deployment_country"] = profile.country_code
    meta["target_host"] = profile.primary_host
    meta["offline_ready"] = diag.offline_ready
    meta["buffer_capacity"] = diag.buffer_capacity

    if diag.offline_ready:
        adapted["offline_sync"] = {
            "enabled": True,
            "max_buffered_events": diag.buffer_capacity,
            "flush_strategy": "on_reconnect",
        }

    if "low_bandwidth_asset_compression" in diag.applied_rules:
        adapted["low_bandwidth_mode"] = True
        elements = adapted.get("elements", [])
        for elem in elements:
            if elem.get("type") == "image":
                elem["lazy_load"] = True
                elem["render_placeholder"] = True

    if profile.locales:
        meta["supported_locales"] = list(profile.locales)

    return adapted


def validate_partner_data_schema(data: dict[str, Any], required_fields: list[str]) -> bool:
    """Verifies that field data conforms to partner synchronization contracts."""
    if not isinstance(data, dict):
        raise PartnerDeploymentError("Partner data must be a dictionary")
    if not required_fields:
        return True

    missing = [f for f in required_fields if f not in data or data[f] is None]
    if missing:
        raise PartnerDeploymentError(f"Missing required partner data fields: {', '.join(missing)}")
    return True
