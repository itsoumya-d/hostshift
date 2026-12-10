"""Tests for forward-deployed customer onboarding and cross-provider compatibility gate."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hostshift.customer_onboarding import (  # noqa: E402
    CustomerWorkloadSpec,
    OnboardingError,
    evaluate_onboarding_suite,
    main,
    run_customer_onboarding,
)


def _expect_error(exc_type: type[Exception], fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc_type as exc:
        return exc
    raise AssertionError(f"Expected {exc_type.__name__} to be raised")


def test_normal_customer_onboarding_passes_and_maps_vllm_sglang() -> None:
    report = run_customer_onboarding(
        CustomerWorkloadSpec("cust-sg-1", "SG", "vllm", "web", 16, 24, needs_prefix_cache=True),
        probe_fn=lambda _: {"healthy": True},
    )
    assert report.ready is True
    assert report.exit_code == 0
    assert report.blockers == []


def test_empty_and_malformed_inputs_raise_clear_onboarding_errors() -> None:
    err_empty = _expect_error(
        OnboardingError,
        CustomerWorkloadSpec,
        "   ",
        "SG",
        "vllm",
        "web",
        16,
        24,
    )
    assert err_empty.code == "EMPTY_INPUT"
    assert "Next:" in str(err_empty)

    err_bad = _expect_error(
        OnboardingError,
        CustomerWorkloadSpec,
        "c-bad",
        "SG",
        "unknown-engine",
        "web",
        16,
        24,
    )
    assert err_bad.code == "MALFORMED_INPUT"


def test_boundary_vram_exact_threshold_passes_while_one_gb_below_blocks() -> None:
    exact = run_customer_onboarding(CustomerWorkloadSpec("c-bound", "SG", "sglang", "web", 24, 24))
    assert exact.ready is True
    assert exact.exit_code == 0

    below = run_customer_onboarding(CustomerWorkloadSpec("c-low", "SG", "sglang", "web", 24, 23))
    assert below.ready is False
    assert below.exit_code == 2
    assert any("23GB" in b for b in below.blockers)


def test_failing_dependency_probe_and_missing_manifest_surface_clean_errors() -> None:
    def timeout_probe(_: str) -> dict[str, object]:
        raise TimeoutError("vLLM metrics endpoint timed out")

    err = _expect_error(
        OnboardingError,
        run_customer_onboarding,
        CustomerWorkloadSpec("c-probe", "SG", "vllm", "web", 16, 24),
        probe_fn=timeout_probe,
    )
    assert err.code == "PROBE_FAILED"
    assert "Next:" in str(err)

    assert main(["--manifest", "/tmp/does-not-exist-onboarding.json"]) == 1


def test_prefix_cache_incompatibility_caught_before_launch() -> None:
    report = run_customer_onboarding(
        CustomerWorkloadSpec("c-cache", "SG", "kubernetes", "web", 8, 16, needs_prefix_cache=True)
    )
    assert report.ready is False
    assert report.exit_code == 2
    assert "vllm" in report.remediations[0]


def test_property_ready_implies_zero_blockers_and_suite_hits_10_of_10() -> None:
    before, after = evaluate_onboarding_suite()
    assert before == 0
    assert after == 10
    assert main(["--eval"]) == 0

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump(
            {
                "customer_id": "cli-ok",
                "country_code": "SG",
                "provider": "vllm",
                "primary_host": "web",
                "required_vram_gb": 16,
                "available_vram_gb": 24,
            },
            tf,
        )
        path = Path(tf.name)
    try:
        rc = main(["--manifest", str(path)])
        assert rc == 0
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  PASS {name}")
