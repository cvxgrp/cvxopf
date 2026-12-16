"""Pure value checks on the parameterized graph, without optimization."""

import numpy as np
import pytest
from experiments.opf_splitting.trust import reuse as r


@pytest.mark.parametrize("case", ["tree9_valley", "case30_ramp"])
@pytest.mark.parametrize("mode", ["prepared", "reuse"])
def test_tangent_and_cost(case, mode):
    kw = r.fixture(case, mode)
    build = r.build_opf_multistep(**kw)
    assert build.numerical_preparation.enabled == (mode == "prepared")
    graph = r.Tangent(build, kw)
    assert graph.model.prob.is_dpp()
    rng = np.random.default_rng(43)
    for _ in range(2):
        origin, p = r.cold.initialize(kw, build, "angle")
        origin["Vm"] += rng.normal(size=origin["Vm"].shape) * 0.02
        p = p + rng.uniform(0, 1, size=p.shape)
        graph.bind(origin, p)
        for m in (graph.dx, graph.dy):
            m.value = rng.uniform(-0.064, 0.064, size=graph.nodes)
        v = r.method.voltage(origin).T
        ref = r.method.tangent(v, graph.dx, graph.dy, graph.pairs)
        for q, x in zip(graph.expressions, ref, strict=True):
            np.testing.assert_allclose(q.value, x.value, atol=1e-12, rtol=0)
        d = (graph.dx.value + 1j * graph.dy.value).T
        physical = kw["delta"] * p @ r.econ.losses(build, d)
        np.testing.assert_allclose(graph.loss.value, physical, atol=1e-10, rtol=1e-12)
