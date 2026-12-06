"""Autonomous mobile robot (AMR) behaviour state machine with robust error handling.

A small, deterministic behaviour model: typed events drive transitions
between operating states, battery-driven transitions are guarded by
configurable thresholds, and faults route to an error-recovery state
instead of crashing the loop. Invalid events for the current state are
reported as rejected results (state unchanged); malformed input raises
AmrStateMachineError saying what to pass instead. This is a behaviour
model only - it does not drive motors, run SLAM, or talk to ROS.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class AmrStateMachineError(ValueError):
    """Malformed AMR input (bad event, battery value, or configuration)."""


class AmrState(StrEnum):
    IDLE = "idle"
    NAVIGATING = "navigating"
    PAUSED = "paused"
    CHARGING = "charging"
    ERROR_RECOVERY = "error_recovery"


@dataclass(frozen=True)
class AmrEvent:
    kind: str
    battery_percent: float | None = None
    error_code: str | None = None


@dataclass(frozen=True)
class TransitionResult:
    previous_state: AmrState
    new_state: AmrState
    event_kind: str
    accepted: bool
    reason: str


_SIMPLE_TRANSITIONS: dict[tuple[AmrState, str], AmrState] = {
    (AmrState.IDLE, "assign_task"): AmrState.NAVIGATING,
    (AmrState.NAVIGATING, "task_complete"): AmrState.IDLE,
    (AmrState.NAVIGATING, "pause"): AmrState.PAUSED,
    (AmrState.PAUSED, "resume"): AmrState.NAVIGATING,
    (AmrState.ERROR_RECOVERY, "reset"): AmrState.IDLE,
}

_GUARDED_KINDS = ("low_battery", "charge_complete", "fault")

ALL_EVENT_KINDS: frozenset[str] = frozenset(
    {kind for _, kind in _SIMPLE_TRANSITIONS} | set(_GUARDED_KINDS)
)


class AmrStateMachine:
    """Deterministic AMR behaviour state machine.

    Unexpected but well-formed events never raise: they return a rejected
    TransitionResult with the state unchanged and the allowed events
    listed in the reason. Malformed input (unknown kind, battery out of
    range, fault without a code) raises AmrStateMachineError.
    """

    def __init__(
        self,
        initial_state: AmrState = AmrState.IDLE,
        low_battery_threshold: float = 20.0,
        resume_battery_percent: float = 80.0,
    ) -> None:
        if not isinstance(initial_state, AmrState):
            raise AmrStateMachineError(
                f"Invalid initial_state {initial_state!r}. Next: pass one of "
                f"{[s.value for s in AmrState]}."
            )
        if not (
            math.isfinite(low_battery_threshold)
            and math.isfinite(resume_battery_percent)
            and 0.0 <= low_battery_threshold < resume_battery_percent <= 100.0
        ):
            raise AmrStateMachineError(
                f"Invalid battery thresholds: low_battery_threshold={low_battery_threshold}, "
                f"resume_battery_percent={resume_battery_percent}. Next: use "
                "0 <= low_battery_threshold < resume_battery_percent <= 100."
            )
        self._state = initial_state
        self._low_battery_threshold = float(low_battery_threshold)
        self._resume_battery_percent = float(resume_battery_percent)
        self._history: list[TransitionResult] = []

    @property
    def state(self) -> AmrState:
        return self._state

    @property
    def history(self) -> tuple[TransitionResult, ...]:
        return tuple(self._history)

    def allowed_events(self) -> tuple[str, ...]:
        allowed = {kind for (state, kind) in _SIMPLE_TRANSITIONS if state is self._state}
        if self._state in (AmrState.NAVIGATING, AmrState.PAUSED):
            allowed.add("low_battery")
        if self._state is AmrState.CHARGING:
            allowed.add("charge_complete")
        if self._state in (AmrState.NAVIGATING, AmrState.PAUSED, AmrState.CHARGING):
            allowed.add("fault")
        return tuple(sorted(allowed))

    def transition(self, event: AmrEvent) -> TransitionResult:
        if not isinstance(event, AmrEvent):
            raise AmrStateMachineError(
                "event must be an AmrEvent. Next: pass AmrEvent(kind=..., "
                "battery_percent=..., error_code=...)."
            )
        if not isinstance(event.kind, str) or not event.kind.strip():
            raise AmrStateMachineError(
                "event kind must be a non-empty string. Next: pass a kind such as 'assign_task'."
            )
        kind = event.kind.strip().lower()
        if kind not in ALL_EVENT_KINDS:
            raise AmrStateMachineError(
                f"Unknown AMR event '{event.kind}'. Next: use one of {sorted(ALL_EVENT_KINDS)}."
            )
        battery = event.battery_percent
        if battery is not None and (
            isinstance(battery, bool)
            or not isinstance(battery, (int, float))
            or not math.isfinite(battery)
            or not 0.0 <= float(battery) <= 100.0
        ):
            raise AmrStateMachineError(
                f"battery_percent must be between 0 and 100 (got {battery!r}). "
                "Next: pass the current battery percent in that range."
            )
        if kind == "fault" and not (event.error_code and str(event.error_code).strip()):
            raise AmrStateMachineError(
                "error_code is required for fault events. Next: pass "
                "AmrEvent(kind='fault', error_code='MOTOR_STALL')."
            )
        if kind in ("low_battery", "charge_complete") and battery is None:
            raise AmrStateMachineError(
                f"battery_percent is required for '{kind}' events. "
                "Next: pass the current battery percent."
            )

        current = self._state
        result = self._apply_guarded_or_simple(current, kind, event)
        if result.accepted:
            self._state = result.new_state
        self._history.append(result)
        return result

    def _apply_guarded_or_simple(
        self, current: AmrState, kind: str, event: AmrEvent
    ) -> TransitionResult:
        battery = float(event.battery_percent) if event.battery_percent is not None else None

        if kind == "low_battery" and current in (AmrState.NAVIGATING, AmrState.PAUSED):
            assert battery is not None
            if battery <= self._low_battery_threshold:
                return TransitionResult(
                    current, AmrState.CHARGING, kind, True,
                    f"Battery {battery:.1f}% at or below the low-battery threshold "
                    f"{self._low_battery_threshold:.1f}%.",
                )
            return TransitionResult(
                current, current, kind, False,
                f"Battery {battery:.1f}% is above the low-battery threshold "
                f"{self._low_battery_threshold:.1f}%; staying in {current.value}.",
            )

        if kind == "charge_complete" and current is AmrState.CHARGING:
            assert battery is not None
            if battery >= self._resume_battery_percent:
                return TransitionResult(
                    current, AmrState.IDLE, kind, True,
                    f"Battery {battery:.1f}% reached the resume threshold "
                    f"{self._resume_battery_percent:.1f}%.",
                )
            return TransitionResult(
                current, current, kind, False,
                f"Battery {battery:.1f}% is below the resume threshold "
                f"{self._resume_battery_percent:.1f}%; staying in charging.",
            )

        if kind == "fault" and current in (AmrState.NAVIGATING, AmrState.PAUSED, AmrState.CHARGING):
            return TransitionResult(
                current, AmrState.ERROR_RECOVERY, kind, True,
                f"Fault {str(event.error_code).strip()}: entering error recovery.",
            )

        new_state = _SIMPLE_TRANSITIONS.get((current, kind))
        if new_state is not None:
            return TransitionResult(
                current, new_state, kind, True,
                f"Event '{kind}' accepted in state {current.value}.",
            )
        return self._rejected(current, kind)

    def _rejected(self, current: AmrState, kind: str) -> TransitionResult:
        allowed = self.allowed_events()
        reason = (
            f"Event '{kind}' is not allowed in state '{current.value}'. "
            f"Next: allowed events are {', '.join(allowed) if allowed else 'none'}."
        )
        if current is AmrState.ERROR_RECOVERY:
            reason += " Send 'reset' to return to idle."
        return TransitionResult(current, current, kind, False, reason)

    def run_events(self, events: Iterable[AmrEvent]) -> tuple[TransitionResult, ...]:
        """Apply a stream of events; a failing stream keeps the last good state."""
        try:
            iterator = iter(events)
        except TypeError as exc:
            raise AmrStateMachineError(
                f"events must be an iterable of AmrEvent ({exc}). "
                "Next: pass a list or generator of AmrEvent."
            ) from exc

        results: list[TransitionResult] = []
        while True:
            try:
                event = next(iterator)
            except StopIteration:
                break
            except Exception as exc:
                raise AmrStateMachineError(
                    f"Event stream failed after {len(results)} events in state "
                    f"'{self._state.value}': {exc}. Next: check the event source "
                    "and resend unprocessed events."
                ) from exc
            results.append(self.transition(event))
        return tuple(results)
