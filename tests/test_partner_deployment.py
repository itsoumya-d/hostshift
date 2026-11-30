"""Unit tests for forward-deployed partner systems diagnosis and adaptation."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hostshift.partner_deployment import (
    DeploymentDiagnosticReport,
    PartnerDeploymentError,
    PartnerEnvironmentProfile,
    adapt_uispec_for_partner,
    diagnose_partner_environment,
    validate_partner_data_schema,
)


def test_partner_deployment_normal_adaptation() -> None:
    profile = PartnerEnvironmentProfile(
        partner_id="ngo_rural_health",
        country_code="IND",
        connectivity_mode="intermittent",
        bandwidth_kbps=64,
        primary_host="flutter",
        locales=["en", "hi"],
    )
    report: DeploymentDiagnosticReport = diagnose_partner_environment(profile)
    assert report.compatible is True
    assert report.target_host == "flutter"
    assert report.offline_ready is True
    assert report.buffer_capacity == 100
    assert "low_bandwidth_asset_compression" in report.applied_rules
    assert "enforce_offline_action_buffering" in report.applied_rules

    uispec = {
        "id": "spec_field_intake",
        "elements": [{"type": "image", "src": "banner.png"}],
    }
    adapted = adapt_uispec_for_partner(uispec, profile)
    assert adapted["metadata"]["partner_id"] == "ngo_rural_health"
    assert adapted["offline_sync"]["enabled"] is True
    assert adapted["low_bandwidth_mode"] is True
    assert adapted["elements"][0]["lazy_load"] is True
    assert uispec.get("metadata") is None


def test_partner_deployment_empty_profile_rejected() -> None:
    with pytest.raises(PartnerDeploymentError, match="partner_id cannot be empty"):
        diagnose_partner_environment(PartnerEnvironmentProfile(partner_id="", country_code="IND"))

    with pytest.raises(PartnerDeploymentError, match="bandwidth_kbps must be positive"):
        diagnose_partner_environment(
            PartnerEnvironmentProfile(partner_id="p1", country_code="IND", bandwidth_kbps=0)
        )


def test_partner_deployment_malformed_connectivity_error() -> None:
    with pytest.raises(PartnerDeploymentError, match="Invalid connectivity_mode"):
        diagnose_partner_environment(
            PartnerEnvironmentProfile(
                partner_id="p1",
                country_code="IND",
                connectivity_mode="satellite_mesh_invalid",
            )
        )

    with pytest.raises(PartnerDeploymentError, match="Invalid country_code"):
        diagnose_partner_environment(
            PartnerEnvironmentProfile(partner_id="p1", country_code="TOOLONG_COUNTRY")
        )


def test_partner_deployment_boundary_bandwidth_limits() -> None:
    # Exactly on 100 kbps threshold: compression applies
    p_100 = PartnerEnvironmentProfile(partner_id="p_bound", country_code="KE", bandwidth_kbps=100)
    rep_100 = diagnose_partner_environment(p_100)
    assert "low_bandwidth_asset_compression" in rep_100.applied_rules

    # 101 kbps: compression rule does not trigger
    p_101 = PartnerEnvironmentProfile(partner_id="p_bound", country_code="KE", bandwidth_kbps=101)
    rep_101 = diagnose_partner_environment(p_101)
    assert "low_bandwidth_asset_compression" not in rep_101.applied_rules


def test_partner_deployment_unsupported_host_missing_fails() -> None:
    with pytest.raises(PartnerDeploymentError, match="Unsupported primary_host"):
        diagnose_partner_environment(
            PartnerEnvironmentProfile(
                partner_id="p_bad_host", country_code="BD", primary_host="symbian_os"
            )
        )


def test_partner_deployment_offline_buffering_invariant() -> None:
    for mode in ["intermittent", "offline"]:
        prof = PartnerEnvironmentProfile(
            partner_id=f"p_{mode}",
            country_code="UG",
            connectivity_mode=mode,
        )
        rep = diagnose_partner_environment(prof)
        assert rep.offline_ready is True
        assert rep.buffer_capacity >= 100

    prof_online = PartnerEnvironmentProfile(
        partner_id="p_online", country_code="UG", connectivity_mode="online"
    )
    rep_online = diagnose_partner_environment(prof_online)
    assert rep_online.offline_ready is False
    assert rep_online.buffer_capacity == 0


def test_partner_deployment_schema_validation_error_and_success() -> None:
    valid_payload = {
        "patient_id": "P-101",
        "timestamp": "2026-11-30T10:00:00Z",
        "clinic_code": "CL-09",
    }
    assert validate_partner_data_schema(valid_payload, ["patient_id", "timestamp"]) is True
    assert validate_partner_data_schema(valid_payload, []) is True

    with pytest.raises(
        PartnerDeploymentError, match="Missing required partner data fields: missing_metric"
    ):
        validate_partner_data_schema(valid_payload, ["patient_id", "missing_metric"])

    with pytest.raises(PartnerDeploymentError, match="must be a dictionary"):
        validate_partner_data_schema("invalid_string_payload", ["patient_id"])  # type: ignore[arg-type]


if __name__ == "__main__":
    test_partner_deployment_normal_adaptation()
    test_partner_deployment_empty_profile_rejected()
    test_partner_deployment_malformed_connectivity_error()
    test_partner_deployment_boundary_bandwidth_limits()
    test_partner_deployment_unsupported_host_missing_fails()
    test_partner_deployment_offline_buffering_invariant()
    test_partner_deployment_schema_validation_error_and_success()
    print("  PASS  test_partner_deployment")
    print("\n7/7 passed")
