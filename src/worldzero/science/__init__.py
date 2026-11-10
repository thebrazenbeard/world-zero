"""Scientific-control primitives for World Zero."""

from .benchmarks import (
    BenchmarkManifest,
    BenchmarkRegistry,
    calibration_only_observation_ids,
)
from .canonical import canonical_json_bytes, content_digest
from .claims import ClaimRecord, ClaimRegistry, SourceRef
from .comparison import ClaimComparison, FamilyRunResult, compare
from .comparison_protocol import (
    ComparisonProtocol,
    ComparisonProtocolV1,
    ComparisonSubject,
    DecisionRule,
    MetricSpec,
)
from .families import FamilyRegistry, ModelFamilyManifest
from .implementation_coverage import (
    ImplementationBinding,
    ImplementationCoverage,
    validate_coverage,
)
from .lineage import LineageRef, LineageRegistry
from .mechanisms import (
    ComplexityCost,
    MechanismAdmission,
    MechanismRegistry,
    assert_f7_admissible,
)
from .observations import ObservationMapping, summarize_independence
from .partitions import EvidencePartition, PartitionSet, assert_no_holdout_leakage
from .topology import CausalTopologyV2, KillTest, TopologyNode, TopologyRelation
from .types import (
    AdmissionDisposition,
    BenchmarkResultLabel,
    ControlMode,
    EvidenceClass,
    IdentifiabilityClass,
    StructuralResultLabel,
)

__all__ = [
    "AdmissionDisposition",
    "BenchmarkManifest",
    "BenchmarkRegistry",
    "BenchmarkResultLabel",
    "CausalTopologyV2",
    "ClaimComparison",
    "ClaimRecord",
    "ClaimRegistry",
    "ComparisonProtocol",
    "ComparisonProtocolV1",
    "ComparisonSubject",
    "ComplexityCost",
    "ControlMode",
    "DecisionRule",
    "EvidenceClass",
    "EvidencePartition",
    "FamilyRegistry",
    "FamilyRunResult",
    "IdentifiabilityClass",
    "ImplementationBinding",
    "ImplementationCoverage",
    "KillTest",
    "LineageRef",
    "LineageRegistry",
    "MechanismAdmission",
    "MechanismRegistry",
    "MetricSpec",
    "ModelFamilyManifest",
    "ObservationMapping",
    "PartitionSet",
    "SourceRef",
    "StructuralResultLabel",
    "TopologyNode",
    "TopologyRelation",
    "assert_f7_admissible",
    "assert_no_holdout_leakage",
    "calibration_only_observation_ids",
    "canonical_json_bytes",
    "compare",
    "content_digest",
    "summarize_independence",
    "validate_coverage",
]
