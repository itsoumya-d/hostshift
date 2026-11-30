"""HostShift integration with llm-control-plane.

Provides trace auditing, token cost attribution, and verify-and-repair loop
adapters for UISpec generation over llm-control-plane gateway interfaces.
"""

from .adapter import LLMControlPlaneAdapter

__all__ = ["LLMControlPlaneAdapter"]
