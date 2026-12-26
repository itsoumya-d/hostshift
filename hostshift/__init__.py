"""HostShift: measuring cross-platform portability of LLM-generated UIs.

    from hostshift import runner
    from hostshift.render import open_session
    from hostshift.workflows import (
        FinancialWorkflowConfig,
        WorkflowStep,
        execute_workflow_transition,
        synthesize_workflow_uispec,
    )

The command line is the primary interface:

    hostshift --version
    hostshift plan | lint | demo | report | calibrate | coverage
"""

from __future__ import annotations

from .amr_state_machine import (
    ALL_EVENT_KINDS,
    AmrEvent,
    AmrState,
    AmrStateMachine,
    AmrStateMachineError,
    TransitionResult,
)
from .customer_onboarding import (
    CustomerWorkloadSpec,
    OnboardingError,
    OnboardingReport,
    evaluate_onboarding_suite,
    run_customer_onboarding,
)
from .edge_runtime import (
    DeviceConstraintProfile,
    EdgeRuntimeAdapter,
    EdgeRuntimeError,
    EdgeRuntimeEvaluation,
    InferenceProbe,
    ProbeMeasurement,
    RuntimeBackendError,
    SpeechModelConfig,
    StaticInferenceProbe,
)
from .partner_deployment import (
    DeploymentDiagnosticReport,
    PartnerDeploymentError,
    PartnerEnvironmentProfile,
    adapt_uispec_for_partner,
    diagnose_partner_environment,
    validate_partner_data_schema,
)
from .shared_ui_gate import (
    SharedComponentContract,
    SharedUiGateError,
    UiConsistencyReport,
    check_shared_ui_consistency,
    evaluate_shared_ui_suite,
)
from .telemetry import (
    ClusterTelemetryReport,
    HealthThresholds,
    NodeHealthEvaluation,
    NodeTelemetrySample,
    aggregate_cluster_telemetry,
    detect_degraded_nodes,
    evaluate_node_telemetry,
    summarize_telemetry_json,
)
from .workflows import (
    FinancialWorkflowConfig,
    WorkflowStep,
    execute_workflow_transition,
    synthesize_workflow_uispec,
)

__version__ = "0.2.0"

__all__ = [
    "ALL_EVENT_KINDS",
    "AmrEvent",
    "AmrState",
    "AmrStateMachine",
    "AmrStateMachineError",
    "TransitionResult",
    "ClusterTelemetryReport",
    "CustomerWorkloadSpec",
    "DeploymentDiagnosticReport",
    "DeviceConstraintProfile",
    "EdgeRuntimeAdapter",
    "EdgeRuntimeError",
    "EdgeRuntimeEvaluation",
    "FinancialWorkflowConfig",
    "HealthThresholds",
    "InferenceProbe",
    "NodeHealthEvaluation",
    "NodeTelemetrySample",
    "OnboardingError",
    "OnboardingReport",
    "PartnerDeploymentError",
    "PartnerEnvironmentProfile",
    "ProbeMeasurement",
    "RuntimeBackendError",
    "SharedComponentContract",
    "SharedUiGateError",
    "SpeechModelConfig",
    "StaticInferenceProbe",
    "UiConsistencyReport",
    "WorkflowStep",
    "__version__",
    "adapt_uispec_for_partner",
    "aggregate_cluster_telemetry",
    "check_shared_ui_consistency",
    "detect_degraded_nodes",
    "diagnose_partner_environment",
    "evaluate_node_telemetry",
    "evaluate_onboarding_suite",
    "evaluate_shared_ui_suite",
    "execute_workflow_transition",
    "run_customer_onboarding",
    "summarize_telemetry_json",
    "synthesize_workflow_uispec",
    "validate_partner_data_schema",
]
