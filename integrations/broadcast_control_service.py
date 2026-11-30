"""Pythonic package loader for integrations/broadcast-control-service."""

import importlib.util
import sys
from pathlib import Path

_pkg_dir = Path(__file__).parent / "broadcast-control-service"
_init_file = _pkg_dir / "__init__.py"

_spec = importlib.util.spec_from_file_location(
    "integrations.broadcast_control_service",
    _init_file,
    submodule_search_locations=[str(_pkg_dir)],
)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Cannot load package from {_init_file}")

_mod = importlib.util.module_from_spec(_spec)
sys.modules["integrations.broadcast_control_service"] = _mod
_spec.loader.exec_module(_mod)

BroadcastConfig = _mod.BroadcastConfig
BroadcastControlAdapter = _mod.BroadcastControlAdapter
BroadcastDeploymentResult = _mod.BroadcastDeploymentResult
BroadcastGovernanceBridge = _mod.BroadcastGovernanceBridge

__all__ = [
    "BroadcastConfig",
    "BroadcastControlAdapter",
    "BroadcastDeploymentResult",
    "BroadcastGovernanceBridge",
]
