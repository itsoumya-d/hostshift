"""Shared UI component consistency and cross-target parity gate.

Checks registered component contracts against multiple target ``Widget`` trees
(for example desktop and browser shells) to catch duplicate IDs, missing
counterparts, kind mismatches, missing accessible names, off-palette tokens,
and contrast violations before release.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from .visual_fidelity import layout_coherence_score
from .widgettree import CANONICAL_KINDS, Widget


class SharedUiGateError(ValueError):
    """Raised on invalid contracts, empty targets, or catalog loader failures."""


@dataclass(frozen=True)
class SharedComponentContract:
    """Contract every target UI tree must satisfy for one shared component."""

    component_id: str
    kind: str
    require_name: bool = True
    require_focusable: bool = False
    allowed_tokens: tuple[str, ...] = ()
    min_contrast_ratio: float = 4.5


@dataclass(frozen=True)
class UiConsistencyReport:
    """Structured verdict for one shared-UI consistency check across targets."""

    passed: bool
    checked_components: int
    total_checks: int
    passed_checks: int
    parity_score: float
    target_names: tuple[str, ...]
    violations: tuple[str, ...]


def _validate_inputs(
    contracts: Sequence[SharedComponentContract],
    target_trees: Mapping[str, Widget],
    min_parity: float,
) -> list[SharedComponentContract]:
    if not isinstance(contracts, Sequence) or isinstance(contracts, (str, bytes)):
        raise SharedUiGateError("contracts must be a sequence of SharedComponentContract")
    if not contracts:
        raise SharedUiGateError("contracts must be non-empty")
    if not isinstance(target_trees, Mapping) or not target_trees:
        raise SharedUiGateError("target_trees must be a non-empty mapping of target -> Widget")
    if isinstance(min_parity, bool) or not (0.0 <= float(min_parity) <= 1.0):
        raise SharedUiGateError(f"min_parity must be within [0.0, 1.0], got {min_parity!r}")

    seen_ids: set[str] = set()
    validated: list[SharedComponentContract] = []
    for c in contracts:
        if not isinstance(c, SharedComponentContract):
            raise SharedUiGateError(f"expected SharedComponentContract, got {type(c).__name__}")
        cid = c.component_id.strip()
        if not cid:
            raise SharedUiGateError("component_id must be non-empty")
        if cid in seen_ids:
            raise SharedUiGateError(f"duplicate component_id in contracts: {cid!r}")
        if c.kind not in CANONICAL_KINDS:
            raise SharedUiGateError(
                f"component {cid!r} has non-canonical kind {c.kind!r}; use CANONICAL_KINDS"
            )
        if isinstance(c.min_contrast_ratio, bool) or c.min_contrast_ratio < 1.0:
            raise SharedUiGateError(
                f"component {cid!r} min_contrast_ratio must be >= 1.0, got {c.min_contrast_ratio!r}"
            )
        seen_ids.add(cid)
        validated.append(c)
    return validated


def check_shared_ui_consistency(
    contracts: Sequence[SharedComponentContract],
    target_trees: Mapping[str, Widget],
    *,
    component_meta: Mapping[str, Mapping[str, Mapping[str, object]]] | None = None,
    min_parity: float = 0.90,
    catalog_loader: Callable[[], Sequence[SharedComponentContract]] | None = None,
) -> UiConsistencyReport:
    """Validate shared component contracts across desktop, browser, or mobile Widget trees."""
    loaded = contracts
    if catalog_loader is not None:
        try:
            loaded = catalog_loader()
        except Exception as exc:
            raise SharedUiGateError(f"catalog loader failed: {exc}") from exc

    items = _validate_inputs(loaded, target_trees, min_parity)
    violations: list[str] = []
    total_checks = 0
    passed_checks = 0
    target_names = tuple(sorted(target_trees))

    for target in target_names:
        tree = target_trees[target]
        if not isinstance(tree, Widget):
            raise SharedUiGateError(f"target {target!r} tree must be a Widget")

        by_id: dict[str, Widget] = {}
        dup_ids: set[str] = set()
        for node in tree.walk():
            if not node.node_id:
                continue
            if node.node_id in by_id:
                dup_ids.add(node.node_id)
            else:
                by_id[node.node_id] = node

        total_checks += 1
        if dup_ids:
            violations.append(f"{target}:duplicate_ids:{','.join(sorted(dup_ids))}")
        else:
            passed_checks += 1

        meta_for_target = (component_meta or {}).get(target, {})
        for c in items:
            cid = c.component_id
            total_checks += 1
            node = by_id.get(cid)
            if node is None:
                violations.append(f"{target}:{cid}:missing")
                continue
            if node.kind != c.kind:
                violations.append(f"{target}:{cid}:kind_mismatch:{node.kind}!={c.kind}")
                continue
            if c.require_name and not (node.name and node.name.strip()):
                violations.append(f"{target}:{cid}:missing_name")
                continue
            if c.require_focusable and not node.focusable:
                violations.append(f"{target}:{cid}:not_focusable")
                continue
            meta = meta_for_target.get(cid, {})
            if c.allowed_tokens:
                token = meta.get("token")
                if not isinstance(token, str) or token not in c.allowed_tokens:
                    violations.append(f"{target}:{cid}:invalid_token:{token!r}")
                    continue
            ratio = meta.get("contrast_ratio")
            if ratio is not None:
                if isinstance(ratio, bool) or not isinstance(ratio, (int, float)):
                    violations.append(f"{target}:{cid}:invalid_contrast:{ratio!r}")
                    continue
                if float(ratio) < c.min_contrast_ratio:
                    violations.append(
                        f"{target}:{cid}:low_contrast:{ratio}<{c.min_contrast_ratio}"
                    )
                    continue
            passed_checks += 1

    parity_score = round(passed_checks / total_checks, 4) if total_checks else 0.0
    passed = not violations and parity_score >= min_parity
    return UiConsistencyReport(
        passed=passed,
        checked_components=len(items),
        total_checks=total_checks,
        passed_checks=passed_checks,
        parity_score=parity_score,
        target_names=target_names,
        violations=tuple(sorted(violations)),
    )


def evaluate_shared_ui_suite() -> dict[str, object]:
    """Run 12 deterministic cases comparing coherence-only baseline vs shared UI gate."""
    start = time.perf_counter()
    contracts = (
        SharedComponentContract("btn-submit", "action", True, True, ("accent.primary",), 4.5),
        SharedComponentContract("inp-cmd", "input", True, True, ("surface.input",), 4.5),
    )
    ok_meta = {
        "btn-submit": {"token": "accent.primary", "contrast_ratio": 7.0},
        "inp-cmd": {"token": "surface.input", "contrast_ratio": 6.2},
    }

    def bm(btn_tok: str = "accent.primary", contrast: object = 7.0) -> dict[str, dict]:
        return {**ok_meta, "btn-submit": {"token": btn_tok, "contrast_ratio": contrast}}

    def tree(btn_name="Submit", btn_kind="action", btn_focus=True, dup=False, drop_btn=False):
        kids = [Widget("input", name="Command", node_id="inp-cmd", focusable=True)]
        if not drop_btn:
            kids.append(Widget(btn_kind, name=btn_name, node_id="btn-submit", focusable=btn_focus))
        if dup:
            kids.append(Widget("action", name="Extra", node_id="btn-submit", focusable=True))
        return Widget("container", name="Panel", node_id="root", children=kids)

    m_ok = {"desktop": ok_meta, "browser": ok_meta}
    cases = [
        ("clean_dual", {"desktop": tree(), "browser": tree()}, m_ok, True),
        ("boundary_4_5", {"desktop": tree(), "browser": tree()},
         {"desktop": bm(contrast=4.5), "browser": ok_meta}, True),
        ("missing_label", {"desktop": tree(), "browser": tree(btn_name="")}, m_ok, False),
        ("missing_btn", {"desktop": tree(), "browser": tree(drop_btn=True)}, m_ok, False),
        ("kind_mismatch", {"desktop": tree(), "browser": tree(btn_kind="text")}, m_ok, False),
        ("not_focusable", {"desktop": tree(), "browser": tree(btn_focus=False)}, m_ok, False),
        ("dup_id", {"desktop": tree(), "browser": tree(dup=True)}, m_ok, False),
        ("bad_token", {"desktop": tree(), "browser": tree()},
         {"desktop": ok_meta, "browser": bm("raw.hex")}, False),
        ("low_contrast", {"desktop": tree(), "browser": tree()},
         {"desktop": ok_meta, "browser": bm(contrast=4.49)}, False),
        ("no_tok_meta", {"desktop": tree(), "browser": tree()},
         {"desktop": ok_meta, "browser": {"inp-cmd": ok_meta["inp-cmd"]}}, False),
        ("clean_three", {"desktop": tree(), "browser": tree(), "mobile": tree()},
         {**m_ok, "mobile": ok_meta}, True),
        ("bad_contrast", {"desktop": tree(), "browser": tree()},
         {"desktop": ok_meta, "browser": bm(contrast="hi")}, False),
    ]
    before_ok = sum(
        int(all(layout_coherence_score(t) >= 0.8 for t in ts.values()) == exp)
        for _, ts, _, exp in cases
    )
    after_ok = sum(
        int(check_shared_ui_consistency(contracts, ts, component_meta=m).passed == exp)
        for _, ts, m, exp in cases
    )
    return {
        "total_cases": len(cases),
        "before_correct": before_ok,
        "after_correct": after_ok,
        "elapsed_ms": round((time.perf_counter() - start) * 1000.0, 3),
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint supporting ``--eval``."""
    args = list(argv or [])
    if "--eval" in args or not args:
        print(json.dumps(evaluate_shared_ui_suite(), sort_keys=True))
        return 0
    raise SharedUiGateError(f"unsupported arguments: {args!r} (use --eval)")


if __name__ == "__main__":
    raise SystemExit(main())
