"""Tests for hostshift.shared_ui_gate cross-target component consistency checks."""

from __future__ import annotations

import json

import pytest

from hostshift.shared_ui_gate import (
    SharedComponentContract,
    SharedUiGateError,
    check_shared_ui_consistency,
    evaluate_shared_ui_suite,
    main,
)
from hostshift.widgettree import Widget


def _panel(btn_name: str = "Submit", contrast: float = 7.0) -> tuple[Widget, dict]:
    tree = Widget("container", name="Panel", node_id="root", children=[
        Widget("input", name="Command", node_id="inp-cmd", focusable=True),
        Widget("action", name=btn_name, node_id="btn-submit", focusable=True),
    ])
    meta = {
        "inp-cmd": {"token": "surface.input", "contrast_ratio": 6.0},
        "btn-submit": {"token": "accent.primary", "contrast_ratio": contrast},
    }
    return tree, meta


def _contracts() -> list[SharedComponentContract]:
    return [
        SharedComponentContract("btn-submit", "action", True, True, ("accent.primary",), 4.5),
        SharedComponentContract("inp-cmd", "input", True, True, ("surface.input",), 4.5),
    ]


def test_normal_desktop_and_browser_trees_pass() -> None:
    d_tree, d_meta = _panel()
    b_tree, b_meta = _panel()
    r = check_shared_ui_consistency(_contracts(), {"desktop": d_tree, "browser": b_tree}, component_meta={"desktop": d_meta, "browser": b_meta})
    assert r.passed and r.parity_score == 1.0 and r.checked_components == 2 and r.violations == ()


def test_empty_contracts_or_targets_rejected() -> None:
    d_tree, _ = _panel()
    with pytest.raises(SharedUiGateError, match="non-empty"):
        check_shared_ui_consistency([], {"desktop": d_tree})
    with pytest.raises(SharedUiGateError, match="non-empty"):
        check_shared_ui_consistency(_contracts(), {})


def test_malformed_contract_or_threshold_rejected() -> None:
    d_tree, _ = _panel()
    dup = SharedComponentContract("btn-submit", "action")
    bad_cases = [
        ("bad", {"desktop": d_tree}, {}, "sequence"),
        (_contracts(), {"desktop": d_tree}, {"min_parity": 1.2}, "min_parity"),
        (["nope"], {"desktop": d_tree}, {}, "expected SharedComponentContract"),
        ([SharedComponentContract(" ", "action")], {"desktop": d_tree}, {}, "component_id"),
        ([dup, dup], {"desktop": d_tree}, {}, "duplicate"),
        ([SharedComponentContract("x", "widget")], {"desktop": d_tree}, {}, "non-canonical"),
        ([SharedComponentContract("x", "action", min_contrast_ratio=0.5)], {"desktop": d_tree}, {}, "min_contrast_ratio"),
        (_contracts(), {"desktop": "not-a-widget"}, {}, "must be a Widget"),
    ]
    for c, t, kw, msg in bad_cases:
        with pytest.raises(SharedUiGateError, match=msg):
            check_shared_ui_consistency(c, t, **kw)  # type: ignore[arg-type]


def test_boundary_contrast_and_parity_thresholds() -> None:
    d_tree, d_meta = _panel(contrast=4.5)
    assert check_shared_ui_consistency(_contracts(), {"desktop": d_tree}, component_meta={"desktop": d_meta}).passed
    low_tree, low_meta = _panel(contrast=4.49)
    fail = check_shared_ui_consistency(_contracts(), {"desktop": low_tree}, component_meta={"desktop": low_meta})
    assert not fail.passed and any("low_contrast" in v for v in fail.violations)


def test_catalog_loader_failure_raises_clear_error() -> None:
    d_tree, _ = _panel()
    def boom() -> list[SharedComponentContract]:
        raise TimeoutError("catalog endpoint timed out")
    with pytest.raises(SharedUiGateError, match="catalog loader failed"):
        check_shared_ui_consistency([], {"desktop": d_tree}, catalog_loader=boom)


def test_property_parity_score_invariant_and_target_order_independent() -> None:
    d_tree, d_meta = _panel()
    b_tree, b_meta = _panel(btn_name="")
    r1 = check_shared_ui_consistency(_contracts(), {"desktop": d_tree, "browser": b_tree}, component_meta={"desktop": d_meta, "browser": b_meta})
    r2 = check_shared_ui_consistency(_contracts(), {"browser": b_tree, "desktop": d_tree}, component_meta={"browser": b_meta, "desktop": d_meta})
    assert 0.0 <= r1.parity_score <= 1.0 and r1 == r2


def test_eval_suite_and_cli_exit_zero(capsys: pytest.CaptureFixture[str]) -> None:
    summary = evaluate_shared_ui_suite()
    assert summary["total_cases"] == 12 and summary["after_correct"] == 12
    assert summary["before_correct"] < summary["after_correct"]
    assert main(["--eval"]) == 0
    assert json.loads(capsys.readouterr().out)["after_correct"] == 12
    with pytest.raises(SharedUiGateError, match="unsupported arguments"):
        main(["--unknown"])
