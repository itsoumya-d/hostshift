"""On-device ML and speech runtime compatibility and constraint validation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Protocol

SUPPORTED_BACKENDS = frozenset({"onnx-runtime", "tflite", "qnn-snpe", "coreml"})
SUPPORTED_QUANTIZATION = frozenset({"fp32", "fp16", "int8", "int4"})
QUANTIZATION_SCRATCH_MULTIPLIER = {
    "fp32": 1.60,
    "fp16": 1.35,
    "int8": 1.20,
    "int4": 1.15,
}


class EdgeRuntimeError(ValueError):
    """Raised on empty or malformed on-device model/device configuration."""


class RuntimeBackendError(RuntimeError):
    """Raised when an inference runtime probe fails or times out."""


@dataclass(frozen=True)
class SpeechModelConfig:
    model_id: str
    backend: str
    quantization: str
    model_size_mb: float
    sample_rate_hz: int = 16000
    max_rtf: float = 1.0


@dataclass(frozen=True)
class DeviceConstraintProfile:
    device_id: str
    platform: str
    ram_budget_mb: float
    max_latency_ms: float
    supported_backends: frozenset[str]
    has_npu: bool = False


@dataclass(frozen=True)
class ProbeMeasurement:
    latency_ms: float
    real_time_factor: float
    peak_memory_mb: float


@dataclass(frozen=True)
class EdgeRuntimeEvaluation:
    deployable: bool
    model_id: str
    device_id: str
    backend: str
    estimated_memory_mb: float
    memory_utilization: float
    latency_ms: float
    real_time_factor: float
    reasons: list[str] = field(default_factory=list)
    config_digest: str = ""


class InferenceProbe(Protocol):
    def measure(
        self, model: SpeechModelConfig, device: DeviceConstraintProfile
    ) -> ProbeMeasurement: ...


class StaticInferenceProbe:
    """Deterministic offline inference probe for constrained device simulations."""

    def __init__(self, latency_ms: float, real_time_factor: float, peak_memory_mb: float) -> None:
        self.latency_ms = latency_ms
        self.real_time_factor = real_time_factor
        self.peak_memory_mb = peak_memory_mb

    def measure(
        self, model: SpeechModelConfig, device: DeviceConstraintProfile
    ) -> ProbeMeasurement:
        return ProbeMeasurement(
            latency_ms=self.latency_ms,
            real_time_factor=self.real_time_factor,
            peak_memory_mb=self.peak_memory_mb,
        )


def _validate_inputs(model: SpeechModelConfig, device: DeviceConstraintProfile) -> None:
    if not model.model_id.strip():
        raise EdgeRuntimeError("model_id cannot be empty")
    if model.backend not in SUPPORTED_BACKENDS:
        raise EdgeRuntimeError(f"unsupported inference backend '{model.backend}'")
    if model.quantization not in SUPPORTED_QUANTIZATION:
        raise EdgeRuntimeError(f"unsupported quantization '{model.quantization}'")
    if model.model_size_mb <= 0:
        raise EdgeRuntimeError(f"model_size_mb must be positive, got {model.model_size_mb}")
    if not (8000 <= model.sample_rate_hz <= 48000):
        raise EdgeRuntimeError(
            f"sample_rate_hz must be between 8000 and 48000, got {model.sample_rate_hz}"
        )
    if not (0.0 < model.max_rtf <= 1.0):
        raise EdgeRuntimeError(f"max_rtf must be in (0, 1.0], got {model.max_rtf}")

    if not device.device_id.strip():
        raise EdgeRuntimeError("device_id cannot be empty")
    if not device.platform.strip():
        raise EdgeRuntimeError("platform cannot be empty")
    if device.ram_budget_mb <= 0:
        raise EdgeRuntimeError(f"ram_budget_mb must be positive, got {device.ram_budget_mb}")
    if device.max_latency_ms <= 0:
        raise EdgeRuntimeError(f"max_latency_ms must be positive, got {device.max_latency_ms}")
    if not device.supported_backends:
        raise EdgeRuntimeError("device must declare at least one supported backend")


class EdgeRuntimeAdapter:
    """Evaluates speech and ML inference runtimes against real-world device limits."""

    def evaluate(
        self,
        model: SpeechModelConfig,
        device: DeviceConstraintProfile,
        probe: InferenceProbe,
    ) -> EdgeRuntimeEvaluation:
        _validate_inputs(model, device)

        reasons: list[str] = []
        if model.backend not in device.supported_backends:
            reasons.append(
                f"backend '{model.backend}' not supported by device '{device.device_id}'"
            )

        multiplier = QUANTIZATION_SCRATCH_MULTIPLIER[model.quantization]
        estimated_memory_mb = round(model.model_size_mb * multiplier, 3)

        measurement = probe.measure(model, device)
        if measurement.latency_ms < 0 or measurement.real_time_factor < 0:
            raise RuntimeBackendError("probe returned negative latency or real_time_factor")
        if measurement.peak_memory_mb <= 0:
            raise RuntimeBackendError("probe returned non-positive peak_memory_mb")

        effective_mem = max(estimated_memory_mb, measurement.peak_memory_mb)
        memory_utilization = round(effective_mem / device.ram_budget_mb, 4)

        if effective_mem > device.ram_budget_mb:
            reasons.append(
                f"memory footprint {effective_mem:.1f}MB exceeds "
                f"budget {device.ram_budget_mb:.1f}MB"
            )
        if measurement.latency_ms > device.max_latency_ms:
            reasons.append(
                f"latency {measurement.latency_ms:.1f}ms exceeds SLA {device.max_latency_ms:.1f}ms"
            )
        if measurement.real_time_factor > model.max_rtf:
            reasons.append(
                f"RTF {measurement.real_time_factor:.3f} exceeds budget {model.max_rtf:.3f}"
            )

        digest_payload = json.dumps(
            {
                "model_id": model.model_id,
                "device_id": device.device_id,
                "backend": model.backend,
                "quantization": model.quantization,
                "deployable": len(reasons) == 0,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(digest_payload.encode("utf-8")).hexdigest()

        return EdgeRuntimeEvaluation(
            deployable=len(reasons) == 0,
            model_id=model.model_id,
            device_id=device.device_id,
            backend=model.backend,
            estimated_memory_mb=round(effective_mem, 3),
            memory_utilization=memory_utilization,
            latency_ms=measurement.latency_ms,
            real_time_factor=measurement.real_time_factor,
            reasons=reasons,
            config_digest=digest,
        )
