"""
cvxopf: AC optimal power flow via CVXPY DNLP and IPOPT.

Prerequisites
-------------
The IPOPT system library must be installed before installing this package,
and cyipopt must be installed separately:

  Ubuntu/Debian:
      sudo apt-get install coinor-libipopt-dev
      pip install cyipopt

  macOS:
      brew install ipopt
      pip install cyipopt

  Windows (conda recommended):
      conda install -c conda-forge ipopt
      pip install cyipopt

See https://coin-or.github.io/Ipopt/INSTALL.html for full details.
"""

_IPOPT_INSTALL_HINT = """
cyipopt is not importable. This usually means the IPOPT system library
was not present when cyipopt was built, or cyipopt was never installed.

Install the IPOPT system library first, then install cyipopt:

  Ubuntu/Debian:
      sudo apt-get install coinor-libipopt-dev
      pip install cyipopt

  macOS:
      brew install ipopt
      pip install cyipopt

  Windows (conda recommended):
      conda install -c conda-forge ipopt
      pip install cyipopt

Full instructions: https://coin-or.github.io/Ipopt/INSTALL.html
"""

try:
    import cyipopt  # noqa: F401
except ImportError as e:
    raise ImportError(_IPOPT_INSTALL_HINT) from e

__version__ = "0.1.0"

# Re-export public API
from cvxopf._numerical_preparation import NumericalPreparation
from cvxopf._cost_coordinates import CostAccuracyWarning
from cvxopf.problem import (
    build_opf,
    build_opf_multistep,
    OPFOptions,
    OPFBuild,
    TemporalAssembly,
)
from cvxopf.results import extract_results, compare_to_reference
from cvxopf.socp_diagnostics import (
    SOCPAuditTolerances, audit_socp_relaxation, recover_socp_voltage,
)
from cvxopf.storage import Storage, StorageUnitIdeal
from cvxopf.storage_lossy import SimultaneousOperationError, StorageUnitLossy
from cvxopf.nondispatchable import NondispatchableUnit
from cvxopf.hvdc import HVDCLink, hvdc_from_dcline
from cvxopf.generator import (
    DispatchableGenerator,
    gen_from_matpower,
    max_generation_marginal_cost,
)
from cvxopf.load import Load
from cvxopf.hierarchical import (
    ACCEPTED_SOLVER_STATUSES,
    ACAttemptRecord,
    AttemptOutcome,
    AttemptRole,
    AttemptSourceKind,
    AttemptSlotState,
    ExecutedIntervalRecord,
    HierarchicalAcceptanceTolerances,
    HierarchicalInputs,
    HierarchicalPolicy,
    HierarchicalProvenance,
    HierarchicalResult,
    HierarchicalSolveAudit,
    HierarchicalSolveConfig,
    IPOPTStartEvidence,
    InitializationPolicy,
    InnerTerminalPolicy,
    LayerSolveConfig,
    OuterPlanRecord,
    OuterPolicy,
    OuterTerminalMode,
    ShiftedRecoveryConfig,
    solve_hierarchical_opf,
)
from cvxopf.testcases import make_singlenode_case

__all__ = [
    "build_opf",
    "build_opf_multistep",
    "OPFOptions",
    "NumericalPreparation",
    "CostAccuracyWarning",
    "OPFBuild",
    "TemporalAssembly",
    "extract_results",
    "compare_to_reference",
    "SOCPAuditTolerances",
    "audit_socp_relaxation",
    "recover_socp_voltage",
    "Storage",
    "StorageUnitIdeal",
    "StorageUnitLossy",
    "SimultaneousOperationError",
    "NondispatchableUnit",
    "HVDCLink",
    "hvdc_from_dcline",
    "DispatchableGenerator",
    "gen_from_matpower",
    "max_generation_marginal_cost",
    "Load",
    "ACCEPTED_SOLVER_STATUSES",
    "ACAttemptRecord",
    "AttemptOutcome",
    "AttemptRole",
    "AttemptSourceKind",
    "AttemptSlotState",
    "ExecutedIntervalRecord",
    "HierarchicalAcceptanceTolerances",
    "HierarchicalInputs",
    "HierarchicalPolicy",
    "HierarchicalProvenance",
    "HierarchicalResult",
    "HierarchicalSolveAudit",
    "HierarchicalSolveConfig",
    "IPOPTStartEvidence",
    "InitializationPolicy",
    "InnerTerminalPolicy",
    "LayerSolveConfig",
    "OuterPlanRecord",
    "OuterPolicy",
    "OuterTerminalMode",
    "ShiftedRecoveryConfig",
    "solve_hierarchical_opf",
    "make_singlenode_case",
]
