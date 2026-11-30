"""Governance bridge connecting HostShift UISpec validation to Broadcast Control Service."""

from __future__ import annotations

from dataclasses import dataclass

from .adapter import BroadcastControlAdapter


@dataclass
class BroadcastDeploymentResult:
    graphic_id: int
    rundown_id: int
    is_live: bool
    channel_state: str
    audit_event_count: int
    details: str


class BroadcastGovernanceBridge:
    """Orchestrates automated promotion of verified HostShift specs to live broadcast."""

    def __init__(self, adapter: BroadcastControlAdapter):
        self.adapter = adapter

    def publish_verified_spec(
        self,
        spec_id: str,
        kind: str,
        verified_hosts: list[str],
        interaction_parity: float,
        channel_id: int,
        actor: str = "hostshift-governor",
        auto_take: bool = True,
    ) -> BroadcastDeploymentResult:
        """Promote an evaluated UISpec to broadcast rundown with compliance gating."""
        if interaction_parity < 0.0 or interaction_parity > 1.0:
            raise ValueError(f"interaction_parity must be in [0.0, 1.0], got {interaction_parity}")

        # 1. Register graphic asset with verification metadata
        graphic_payload = {
            "spec_id": spec_id,
            "verified_hosts": verified_hosts,
            "interaction_parity": round(interaction_parity, 4),
            "governance_status": "APPROVED" if interaction_parity >= 0.80 else "PROVISIONAL",
        }
        graphic_code = f"HS-{spec_id.upper()[:16]}"
        graphic_name = f"HostShift {spec_id} ({int(interaction_parity * 100)}% Parity)"

        graphic = self.adapter.create_graphic(
            code=graphic_code,
            name=graphic_name,
            kind=kind,
            payload=graphic_payload,
        )
        graphic_id = graphic["id"]

        # 2. Enqueue into rundown
        rundown = self.adapter.add_rundown(
            channel_id=channel_id,
            graphic_id=graphic_id,
            position=1,
        )
        rundown_id = rundown["id"]

        # 3. Preview step
        self.adapter.preview(rundown_id=rundown_id, actor=actor)

        # 4. Take live if parity meets production threshold and auto_take is requested
        is_live = False
        if auto_take and interaction_parity >= 0.80:
            self.adapter.take(rundown_id=rundown_id, actor=actor)
            is_live = True

        state_resp = self.adapter.get_channel_state(channel_id=channel_id)
        current_state = state_resp.get("state", "UNKNOWN")

        activities = self.adapter.get_rundown_activities(rundown_id=rundown_id)
        act_count = len(activities.get("activities", []))

        return BroadcastDeploymentResult(
            graphic_id=graphic_id,
            rundown_id=rundown_id,
            is_live=is_live,
            channel_state=current_state,
            audit_event_count=act_count,
            details=(
                f"Spec '{spec_id}' verified on {len(verified_hosts)} hosts. "
                f"Live status: {is_live} with {act_count} audit records."
            ),
        )
