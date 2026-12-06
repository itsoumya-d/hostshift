"""Tests for the AMR state machine behaviour and robust error handling."""

from __future__ import annotations

import pytest

from hostshift.amr_state_machine import (
    ALL_EVENT_KINDS,
    AmrEvent,
    AmrState,
    AmrStateMachine,
    AmrStateMachineError,
)


def _navigating():
    machine = AmrStateMachine()
    machine.transition(AmrEvent(kind="assign_task"))
    return machine


def test_amr_normal_task_lifecycle():
    machine = AmrStateMachine()
    assert machine.state is AmrState.IDLE

    started = machine.transition(AmrEvent(kind="assign_task"))
    assert started.accepted is True
    assert started.new_state is AmrState.NAVIGATING
    assert machine.state is AmrState.NAVIGATING

    done = machine.transition(AmrEvent(kind="task_complete"))
    assert done.accepted is True
    assert done.new_state is AmrState.IDLE
    assert [r.event_kind for r in machine.history] == ["assign_task", "task_complete"]


def test_amr_empty_and_invalid_config_rejected():
    machine = AmrStateMachine()
    with pytest.raises(AmrStateMachineError, match="event kind"):
        machine.transition(AmrEvent(kind="  "))
    with pytest.raises(AmrStateMachineError, match="low_battery_threshold"):
        AmrStateMachine(low_battery_threshold=80.0, resume_battery_percent=80.0)
    with pytest.raises(AmrStateMachineError, match="low_battery_threshold"):
        AmrStateMachine(low_battery_threshold=-1.0)


def test_amr_malformed_events_rejected():
    machine = _navigating()
    with pytest.raises(AmrStateMachineError, match="Unknown AMR event"):
        machine.transition(AmrEvent(kind="teleport"))
    with pytest.raises(AmrStateMachineError, match="battery_percent"):
        machine.transition(AmrEvent(kind="low_battery", battery_percent=150.0))
    with pytest.raises(AmrStateMachineError, match="error_code"):
        machine.transition(AmrEvent(kind="fault"))
    with pytest.raises(AmrStateMachineError, match="battery_percent"):
        machine.transition(AmrEvent(kind="low_battery"))


def test_amr_boundary_battery_thresholds():
    machine = _navigating()
    at_limit = machine.transition(AmrEvent(kind="low_battery", battery_percent=20.0))
    assert at_limit.accepted is True
    assert machine.state is AmrState.CHARGING

    charged = machine.transition(AmrEvent(kind="charge_complete", battery_percent=80.0))
    assert charged.accepted is True
    assert machine.state is AmrState.IDLE

    other = _navigating()
    just_above = other.transition(AmrEvent(kind="low_battery", battery_percent=20.01))
    assert just_above.accepted is False
    assert other.state is AmrState.NAVIGATING
    assert "20.0" in just_above.reason


def test_amr_event_stream_failure_preserves_last_good_state():
    machine = AmrStateMachine()

    def broken_stream():
        yield AmrEvent(kind="assign_task")
        raise RuntimeError("telemetry stream timeout")

    with pytest.raises(AmrStateMachineError, match="Event stream failed"):
        machine.run_events(broken_stream())
    assert machine.state is AmrState.NAVIGATING
    assert [r.event_kind for r in machine.history] == ["assign_task"]


def test_amr_fault_recovery_and_rejected_events_do_not_crash():
    machine = _navigating()
    faulted = machine.transition(AmrEvent(kind="fault", error_code="MOTOR_STALL"))
    assert faulted.accepted is True
    assert machine.state is AmrState.ERROR_RECOVERY

    rejected = machine.transition(AmrEvent(kind="assign_task"))
    assert rejected.accepted is False
    assert machine.state is AmrState.ERROR_RECOVERY
    assert "reset" in rejected.reason

    reset = machine.transition(AmrEvent(kind="reset"))
    assert reset.accepted is True
    assert machine.state is AmrState.IDLE


def test_amr_property_every_event_in_every_state_returns_a_result():
    for state in AmrState:
        for kind in sorted(ALL_EVENT_KINDS):
            machine = AmrStateMachine(initial_state=state)
            result = machine.transition(
                AmrEvent(kind=kind, battery_percent=50.0, error_code="TEST_FAULT")
            )
            assert isinstance(result.new_state, AmrState)
            if not result.accepted:
                assert result.new_state is state
                assert machine.state is state
