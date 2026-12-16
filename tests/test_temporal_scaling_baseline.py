"""Temporal scaling baselines for solved and failed problems."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import warnings
from dataclasses import asdict
import subprocess

import cvxpy as cp
import numpy as np
import pytest

from cvxopf.results import extract_results
from cvxopf.characterization import (
    characterize_convex_canonicalization,
    characterize_source_graph,
)
from experiments.m14_time_vectorization import run_m14a as runner
from experiments.m14_time_vectorization.baseline import (
    audit_result,
    build_baseline_fixture,
    json_result,
    result_schema,
)
from experiments.m14_time_vectorization.run_m14a import (
    _run_parent,
    _append_phase,
    _sha256,
    _validate_worker_artifact,
    _write_immutable,
    measure_point,
)


SCHEMA_DIGESTS = {
    ("feasible", "ac"): (
        "b03974feb166237d22fa52fa97ee4a8e89ea116f079aafadf0dfc3aa09a16b26"
    ),
    ("feasible", "lossy_dc"): (
        "d971a431a7ea017041567369d19536902825f35fb02b0e09c54814f7722e852b"
    ),
    ("feasible", "singlenode_dc"): (
        "5201fd2f1f4081c15335b281a85b1b01c59a48be6d523285717766826b64430c"
    ),
    ("infeasible", "ac"): (
        "b4df9b0fdb7bc57b11b72be556cded9b95adec1276b564a65f86224ae02c2a85"
    ),
    ("infeasible", "lossy_dc"): (
        "9240c2ce1d2f527ae5333a108c45a5971feb0fdf726a7f87b371bbd900e08c3b"
    ),
    ("infeasible", "singlenode_dc"): (
        "8e1cd40e5f09546359cc5f7b07ae75b2c4e948e196a7893384268111d3982a53"
    ),
}

FULL_SCHEMA_DIGESTS = {
    "ac": "d6928b0959b39c92dba1a1b97c0fb6c525e9e6e70dc15e6c2330bcb53c52e18a",
    "lossy_dc": ("437b7925b86d942fd29740260032b57a18501fedcc59cbd8b390f90ca3b9dd08"),
    "singlenode_dc": (
        "3a4877807d3d33bf5a050f2156da85f6438a0be4c94a6633f3c167c36a634d11"
    ),
}

FULL_SOURCE_DIGESTS = {
    # Sparse P/Q gathers and batched thermal limits change the source graph.
    "ac": "47a22914ea98a68a572e2290f610a18dfd799d77046330ac259a3a9862355f28",
    "lossy_dc": ("f1eaeb6880471a7cee874d3eba50524d00c1895c5a309686237701847560d87e"),
    "singlenode_dc": (
        "bcdc9b99da36a6e165875ddf11ba91bd3ab0a304ffb3e4edaaabcf0db842e846"
    ),
}

FULL_CANONICAL_DIMENSIONS = {
    "lossy_dc": (66, 31, 96, 127, 66, 218, 18),
    "singlenode_dc": (22, 11, 34, 45, 22, 68, 6),
}

EXPECTED_OBJECTIVES = {
    "ac": 10593.258496096834,
    "lossy_dc": 10432.130660908686,
    "singlenode_dc": 10432.053215494549,
}


def _schema_digest(result: dict) -> str:
    encoded = json.dumps(
        result_schema(result), sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


@pytest.mark.parametrize("formulation", ["ac", "lossy_dc", "singlenode_dc"])
def test_successful_fixture_retains_result_and_state_contract(formulation):
    fixture = build_baseline_fixture(formulation)
    fixture.build.solve()
    result = extract_results(fixture.build)

    assert result["status"] in {cp.OPTIMAL, cp.OPTIMAL_INACCURATE}
    assert _schema_digest(result) == SCHEMA_DIGESTS[("feasible", formulation)]
    assert float(result["objective"]) == pytest.approx(
        EXPECTED_OBJECTIVES[formulation], abs=2e-4
    )
    storage_power = np.asarray(result["b"], dtype=float)
    state = np.asarray(result["soc"], dtype=float)
    preceding = np.vstack(([50.0], state[:-1]))
    np.testing.assert_allclose(state, preceding - storage_power, atol=2e-7)
    np.testing.assert_allclose(state[-1], [50.0], atol=2e-7)
    assert np.isfinite(float(result["storage_cost"]))


@pytest.mark.parametrize("formulation", ["ac", "lossy_dc", "singlenode_dc"])
def test_unreachable_fixture_retains_real_infeasible_schema(formulation):
    fixture = build_baseline_fixture(formulation, outcome="infeasible")
    fixture.build.solve()
    result = extract_results(fixture.build)

    assert result["status"] in {cp.INFEASIBLE, cp.INFEASIBLE_INACCURATE}
    assert _schema_digest(result) == SCHEMA_DIGESTS[("infeasible", formulation)]
    assert result["b"] is None
    assert result["soc"] is None
    assert np.isnan(float(result["objective"]))
    assert json_result(result)["objective"] is None


@pytest.mark.parametrize("formulation", ["ac", "lossy_dc", "singlenode_dc"])
def test_full_component_fixture_retains_schema_and_physical_audit(formulation):
    fixture = build_baseline_fixture(formulation, components="full")
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*not DPP.*")
        fixture.build.solve()
    result = extract_results(fixture.build)

    assert result["status"] in {cp.OPTIMAL, cp.OPTIMAL_INACCURATE}
    assert _schema_digest(result) == FULL_SCHEMA_DIGESTS[formulation]
    source = characterize_source_graph(fixture.build)
    source_digest = hashlib.sha256(
        json.dumps(asdict(source), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert source_digest == FULL_SOURCE_DIGESTS[formulation]
    parameter_schema = {
        record.name: record.shapes for record in source.parameter_schema
    }
    assert parameter_schema["load_inv_base_mva"] == ((), ())
    assert parameter_schema["load_p_mw"] == ((2, 3),)
    assert parameter_schema["load_p_eligible_mw"] == ((2, 3),)
    assert parameter_schema["load_eligibility_mask"] == ((2, 3),)
    assert parameter_schema["storage_inv_baseMVA"] == ((), ())
    assert parameter_schema["nd_inv_baseMVA"] == ((), ())
    if formulation == "ac":
        assert parameter_schema["load_q_mvar"] == ((2, 3),)
    else:
        assert "load_q_mvar" not in parameter_schema
    if formulation != "singlenode_dc":
        assert parameter_schema["hvdc_inv_baseMVA"] == ((), ())
    else:
        assert "hvdc_inv_baseMVA" not in parameter_schema
    if formulation != "ac":
        canonical = characterize_convex_canonicalization(fixture.build)
        assert (
            canonical.canonical_variable_count,
            canonical.equality_rows,
            canonical.nonnegative_rows,
            canonical.coefficient_rows,
            canonical.coefficient_columns,
            canonical.coefficient_nonzeros,
            canonical.quadratic_nonzeros,
        ) == FULL_CANONICAL_DIMENSIONS[formulation]
    residuals = audit_result(fixture, result)
    assert residuals
    assert max(residuals.values()) <= 1e-6
    assert "active_nodal_balance_mw_abs" in residuals
    assert "active_load_service_mw_abs" in residuals
    assert "curtailment_nonnegativity_mw_abs" in residuals
    if formulation == "ac":
        assert "reactive_nodal_balance_mvar_abs" in residuals
        assert "voltage_bound_pu_abs" in residuals
        assert "thermal_limit_mva_abs" in residuals
    elif formulation == "lossy_dc":
        assert "thermal_limit_mw_abs" in residuals


@pytest.mark.parametrize("formulation", ["lossy_dc", "singlenode_dc"])
def test_measurement_record_separates_phases_and_dimensions(formulation):
    record = measure_point(formulation, 1, "case9")

    assert record["status"] in {cp.OPTIMAL, cp.OPTIMAL_INACCURATE}
    assert record["temporal_assembly"] == "stepwise"
    assert record["canonicalization_backend"] == "CPP"
    assert record["canonical_structure"] is not None
    timing = record["timing_seconds"]
    assert all(timing[name] >= 0 for name in timing)
    memory = record["peak_rss_bytes"]
    assert all(memory[name] > 0 for name in memory)
    assert record["serialized_result_bytes"] > 0


def test_ac_measurement_labels_dnlp_canonicalization_as_solve_owned():
    record = measure_point("ac", 1, "case9")
    assert record["canonicalization_backend"] == "DNLP_IPOPT"
    assert record["canonical_structure"] is None
    assert record["timing_seconds"]["canonicalization"] is None
    assert record["peak_rss_bytes"]["after_canonicalization"] is None
    context = record["execution_context"]
    assert len(context["source_fingerprint"]) == 64
    assert context["git_commit"]
    assert context["packages"]["cvxpy"]


def test_artifact_writer_is_immutable(tmp_path: Path):
    destination = tmp_path / "record.json"
    _write_immutable(destination, {"value": 1})
    with pytest.raises(FileExistsError):
        _write_immutable(destination, {"value": 2})
    assert json.loads(destination.read_text()) == {"value": 1}


def test_parent_manifest_hashes_isolated_worker_artifact(tmp_path: Path):
    output = tmp_path / "run"
    args = SimpleNamespace(
        output=output,
        formulations=["singlenode_dc"],
        horizons=[1],
        case="case9",
        timeout_seconds=30.0,
    )
    _run_parent(args)

    manifest = json.loads((output / "manifest.json").read_text())
    record = manifest["records"][0]
    assert record["classification"] == "completed"
    artifact = output / record["artifact"]["path"]
    assert record["artifact"]["bytes"] == artifact.stat().st_size
    assert record["artifact"]["sha256"] == _sha256(artifact)
    phases = output / record["evidence"]["phases"]["path"]
    assert record["evidence"]["phases"]["sha256"] == _sha256(phases)
    assert [json.loads(line)["phase"] for line in phases.read_text().splitlines()] == [
        "construction",
        "canonicalization",
        "solve",
        "extraction",
    ]


def test_worker_artifact_validation_rejects_provenance_drift(tmp_path: Path):
    destination = tmp_path / "worker.json"
    destination.write_text(
        json.dumps(
            {
                "formulation": "lossy_dc",
                "horizon": 1,
                "case": "case9",
                "execution_context": {
                    "git_commit": "commit-a",
                    "source_fingerprint": "source-b",
                },
            }
        )
    )
    with pytest.raises(ValueError, match="source_fingerprint"):
        _validate_worker_artifact(
            destination,
            formulation="lossy_dc",
            horizon=1,
            case_name="case9",
            parent_context={
                "git_commit": "commit-a",
                "source_fingerprint": "source-a",
            },
        )


def test_phase_journal_retains_construction_before_canonical_failure(
    tmp_path: Path, monkeypatch
):
    phase_path = tmp_path / "phases.jsonl"
    phase_path.write_bytes(b"")
    monkeypatch.setattr(
        runner,
        "characterize_convex_canonicalization",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("synthetic canonicalization failure")
        ),
    )
    with pytest.raises(RuntimeError, match="synthetic canonicalization"):
        measure_point(
            "lossy_dc",
            1,
            "case9",
            observer=lambda phase, payload: _append_phase(phase_path, phase, payload),
        )
    records = [json.loads(line) for line in phase_path.read_text().splitlines()]
    assert [record["phase"] for record in records] == ["construction"]
    assert records[0]["source_structure"]["formulation"] == "lossy_dc"


def test_parent_rejects_zero_return_without_worker_artifact(
    tmp_path: Path, monkeypatch
):
    context = {
        "git_commit": "commit",
        "source_fingerprint": "source",
    }
    monkeypatch.setattr(runner, "_execution_context", lambda: context)
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            args=[], returncode=0, stdout=b"", stderr=b""
        ),
    )
    output = tmp_path / "missing"
    _run_parent(
        SimpleNamespace(
            output=output,
            formulations=["lossy_dc"],
            horizons=[1],
            case="case9",
            timeout_seconds=30.0,
        )
    )
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["records"][0]["classification"] == "artifact_missing"


def test_infeasible_fixture_rejects_horizon_that_can_reach_target():
    with pytest.raises(ValueError, match="horizon < 100"):
        build_baseline_fixture("lossy_dc", horizon=100, outcome="infeasible")
