"""Tests for on-device ML & speech runtime adapter."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hostshift.edge_runtime import (
    DeviceConstraintProfile,
    EdgeRuntimeAdapter,
    EdgeRuntimeError,
    ProbeMeasurement,
    RuntimeBackendError,
    SpeechModelConfig,
    StaticInferenceProbe,
)


class _TimeoutInferenceProbe:
    def measure(
        self, model: SpeechModelConfig, device: DeviceConstraintProfile
    ) -> ProbeMeasurement:
        raise RuntimeBackendError(f"probe timed out on {device.device_id} for {model.backend}")


def _sample_device() -> DeviceConstraintProfile:
    return DeviceConstraintProfile(
        device_id="qcs-8gen3-android",
        platform="android-arm64",
        ram_budget_mb=512.0,
        max_latency_ms=120.0,
        supported_backends=frozenset({"onnx-runtime", "qnn-snpe", "tflite"}),
        has_npu=True,
    )


def _sample_model(backend: str = "onnx-runtime") -> SpeechModelConfig:
    return SpeechModelConfig(
        model_id="asr-streaming-tiny-int8",
        backend=backend,
        quantization="int8",
        model_size_mb=95.0,
        sample_rate_hz=16000,
        max_rtf=0.40,
    )


def _assert_raises(exc_type: type[Exception], fn, match: str) -> None:
    try:
        fn()
    except exc_type as exc:
        assert match in str(exc), f"Expected '{match}' in '{exc}'"
        return
    raise AssertionError(f"Expected {exc_type.__name__} matching '{match}'")


def test_normal_on_device_speech_runtime_passes() -> None:
    adapter = EdgeRuntimeAdapter()
    probe = StaticInferenceProbe(latency_ms=42.5, real_time_factor=0.18, peak_memory_mb=130.0)
    res = adapter.evaluate(_sample_model("onnx-runtime"), _sample_device(), probe)
    assert res.deployable is True
    assert res.reasons == []
    assert res.estimated_memory_mb == 130.0
    assert 0.0 < res.memory_utilization < 1.0


def test_empty_model_and_device_inputs_rejected() -> None:
    adapter = EdgeRuntimeAdapter()
    probe = StaticInferenceProbe(latency_ms=30.0, real_time_factor=0.15, peak_memory_mb=100.0)
    empty_model = SpeechModelConfig(model_id="   ", backend="onnx-runtime", quantization="int8", model_size_mb=50.0)
    _assert_raises(EdgeRuntimeError, lambda: adapter.evaluate(empty_model, _sample_device(), probe), "model_id")

    no_backends = DeviceConstraintProfile(
        device_id="dev-1",
        platform="android",
        ram_budget_mb=256.0,
        max_latency_ms=100.0,
        supported_backends=frozenset(),
    )
    _assert_raises(EdgeRuntimeError, lambda: adapter.evaluate(_sample_model(), no_backends, probe), "supported backend")


def test_malformed_backend_and_sample_rate_rejected() -> None:
    adapter = EdgeRuntimeAdapter()
    probe = StaticInferenceProbe(latency_ms=30.0, real_time_factor=0.15, peak_memory_mb=100.0)
    bad_backend = _sample_model("unknown-runtime")
    _assert_raises(EdgeRuntimeError, lambda: adapter.evaluate(bad_backend, _sample_device(), probe), "unsupported inference backend")

    bad_rate = SpeechModelConfig(
        model_id="asr-v1",
        backend="tflite",
        quantization="int8",
        model_size_mb=40.0,
        sample_rate_hz=4000,
    )
    _assert_raises(EdgeRuntimeError, lambda: adapter.evaluate(bad_rate, _sample_device(), probe), "sample_rate_hz")


def test_boundary_memory_and_latency_sla() -> None:
    adapter = EdgeRuntimeAdapter()
    device = _sample_device()
    at_limit = StaticInferenceProbe(latency_ms=120.0, real_time_factor=0.40, peak_memory_mb=512.0)
    res_ok = adapter.evaluate(_sample_model("qnn-snpe"), device, at_limit)
    assert res_ok.deployable is True
    assert res_ok.memory_utilization == 1.0

    over_limit = StaticInferenceProbe(latency_ms=120.5, real_time_factor=0.41, peak_memory_mb=513.0)
    res_fail = adapter.evaluate(_sample_model("qnn-snpe"), device, over_limit)
    assert res_fail.deployable is False
    assert len(res_fail.reasons) == 3


def test_failing_probe_timeout_propagates_clear_error() -> None:
    adapter = EdgeRuntimeAdapter()
    _assert_raises(
        RuntimeBackendError,
        lambda: adapter.evaluate(_sample_model(), _sample_device(), _TimeoutInferenceProbe()),
        "probe timed out",
    )


def test_incompatible_backend_denied_without_crashing() -> None:
    adapter = EdgeRuntimeAdapter()
    probe = StaticInferenceProbe(latency_ms=25.0, real_time_factor=0.12, peak_memory_mb=120.0)
    res = adapter.evaluate(_sample_model("coreml"), _sample_device(), probe)
    assert res.deployable is False
    assert any("not supported by device" in reason for reason in res.reasons)


def test_property_memory_utilization_consistent_and_digest_deterministic() -> None:
    adapter = EdgeRuntimeAdapter()
    model = _sample_model("onnx-runtime")
    device = _sample_device()
    probe = StaticInferenceProbe(latency_ms=40.0, real_time_factor=0.2, peak_memory_mb=128.0)

    eval_a = adapter.evaluate(model, device, probe)
    eval_b = adapter.evaluate(model, device, probe)
    assert eval_a.config_digest == eval_b.config_digest
    assert round(eval_a.estimated_memory_mb / device.ram_budget_mb, 4) == eval_a.memory_utilization


if __name__ == "__main__":
    tests = [
        test_normal_on_device_speech_runtime_passes,
        test_empty_model_and_device_inputs_rejected,
        test_malformed_backend_and_sample_rate_rejected,
        test_boundary_memory_and_latency_sla,
        test_failing_probe_timeout_propagates_clear_error,
        test_incompatible_backend_denied_without_crashing,
        test_property_memory_utilization_consistent_and_digest_deterministic,
    ]
    for fn in tests:
        fn()
        print(f"  PASS {fn.__name__}")
    print(f"\n{len(tests)} assertions passed")
