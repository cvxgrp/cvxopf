"""Hour alignment, interchange signs and retained read-only evidence."""

import json
import pandas as pd
import pytest

from .july import clock, week_mask


def test_hour_ending_at_both_boundaries():
    interval = clock()
    assert len(interval) == 744
    assert interval.start_mst.iloc[0].isoformat() == "2024-07-01T00:00:00-07:00"
    assert interval.start_utc.iloc[0] == pd.Timestamp("2024-07-01T07Z")
    assert interval.end_utc.iloc[-1] == pd.Timestamp("2024-08-01T07Z")
    assert interval.end_utc.diff().dropna().eq(pd.Timedelta(hours=1)).all()
    week = interval[week_mask(interval)]
    assert len(week) == 168
    assert week.end_utc.iloc[0] == pd.Timestamp("2024-07-15T08Z")
    assert week.end_utc.iloc[-1] == pd.Timestamp("2024-07-22T07Z")


@pytest.fixture(scope="module")
def evidence():
    pytest.importorskip("pyarrow")
    pytest.importorskip("openpyxl")
    from . import exchange as ex

    if not all((ex.src.ROOT / k).is_file() for k in ex.src.PINS):
        pytest.skip("requires the pinned July EIA-930 ranges")
    return ex


def test_accounting(evidence):
    ex = evidence
    ops = ex.src.load("operations")
    ties = ex.src.load("interchange")
    frame, pairs, diff = ex.reconcile(ops, ties)
    assert frame.external_out.sum() == -62333
    assert frame.uncancelled_internal.sum() == -153547
    assert frame.reported_out.sum() == -215513
    assert frame.total_minus_pairs.sum() == 367
    assert diff.loc[diff.SRP.ne(0)].index.equals(
        pd.date_range("2024-07-29T08Z", periods=24, freq="h")
    )
    assert frame.loc[week_mask(frame), "external_out"].sum() == 8192
    assert pairs.loc[pairs.other == "LDWP", "overlap_h"].item() == 223
    assert frame.balance_error.abs().max() == 1
    with pytest.raises(ValueError):
        ex.reconcile(ops.iloc[1:], ties)
    with pytest.raises(ValueError):
        ex.reconcile(ops, pd.concat([ties, ties.head(1)]))
    with pytest.raises(ValueError):
        ex.reconcile(ops, ties.drop(ties.index[ties.reporter == "SRP"][0]))


def test_pinned_outputs(evidence, monkeypatch, tmp_path):
    ex = evidence
    if not all((ex.CACHE / k).exists() for k in ex.PINS):
        pytest.skip("requires archived direct EIA comparisons")
    for k in ex.src.PINS:
        (tmp_path / k).write_bytes((ex.src.ROOT / k).read_bytes())
    monkeypatch.setattr(ex.src, "ROOT", tmp_path)
    result, pairs = ex.build()
    assert result == json.loads((ex.HERE / "EXCHANGE.json").read_bytes())
    assert pairs.encode() == (ex.HERE / "EXCHANGE.csv").read_bytes()
    (tmp_path / next(iter(ex.src.PINS))).write_bytes(b"short")
    with pytest.raises(ValueError, match="changed range"):
        ex.src.load("interchange")
