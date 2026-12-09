"""Identify coordinates in the actual DNLP reduction, before IPOPT entry."""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json

import cvxpy as cp
from cvxpy.atoms.affine.binary_operators import MulExpression
import numpy as np
from scipy import sparse


def model_labels(build, captured, side):
    """Keep nonthermal rows in source order and thermal rows keyed by branch/end/time."""
    limits, rows, ratings, mva = captured
    horizon = build.data.get("T", 1)
    batched = side in {"limits-only", "combined"}
    size = len(rows)
    if len(limits) != ((2 if size else 0) if batched else 2 * size):
        raise ValueError("Unexpected production thermal-limit organization")
    thermal = {}
    if batched:
        for end, item in enumerate(limits):
            thermal[item.id] = [("thermal", int(row), end, t) for t in range(horizon) for row in rows]
    else:
        for i, row in enumerate(rows):
            for end in range(2):
                thermal[limits[2 * i + end].id] = [("thermal", int(row), end, t) for t in range(horizon)]
    labels = dict(thermal)
    others = [c for c in build.prob.constraints if c.id not in thermal]
    for i, c in enumerate(others):
        labels[c.id] = [("physical", i, type(c).__name__, j) for j in range(c.size)]
    if (set(labels) != {c.id for c in build.prob.constraints}
            or any(len(labels[c.id]) != c.size for c in build.prob.constraints)):
        raise ValueError("Production constraint inventory differs from the thermal layout")

    channels = {name: "Rp" for name in ("P_vec", "Q_vec")} | {name: "Cg" for name in ("Pg", "Qg")}
    wanted = {build.variables[name].id: (name, key) for name, key in channels.items()}
    found = defaultdict(list)
    expected_sparse = side in {"maps-only", "combined"}

    def walk(e):
        if isinstance(e, MulExpression):
            left, right = e.args
            if getattr(right, "id", None) in wanted and isinstance(left, cp.Constant):
                name, key = wanted[right.id]
                value = left.value
                is_sparse = sparse.issparse(value)
                if np.array_equal(value.toarray() if is_sparse else value, build.data[key]):
                    found[name].append(is_sparse)
        for child in e.args:
            walk(child)

    for constraint in others:
        if any(constraint.args[0] is build.variables[name] for name in ("p", "q")):
            walk(constraint)
    if dict(found) != {name: [expected_sparse] for name in channels}:
        raise ValueError(f"Actual map operands do not match {side}: {dict(found)}")
    return labels, {int(r): float(ratings[r] / mva) for r in rows}, batched


def comparable(data, smooth_record, attr_map, labels, ratings, batched, fixed):
    """Digest physical and shared DNLP coordinates after accounting for rating-only lifts."""
    attrs, reduced, inverse = smooth_record
    bounds = data["_bounds"]
    if bounds.problem is not reduced:
        raise ValueError("The adapter did not consume the observed DNLP reduction")
    roots = {inverse.cons_id_map[attr_map.get(key, key)]: value for key, value in labels.items()}
    variables = {v.id: ("model", v.name(), v.shape) for v in attrs.variables()}
    row_ids, pending, removed = [], [], []
    offset = 0

    def auxiliary(group, extra):
        for i, (constraint, span) in enumerate(extra):
            for j, var in enumerate(constraint.variables()):
                variables.setdefault(var.id, ("aux", group, i, j, var.shape))
            row_ids.extend((at, ("aux", group, i, j)) for j, at in enumerate(span))

    for c in reduced.constraints:
        span = range(offset, offset + c.size)
        offset += c.size
        if c.id not in roots:
            pending.append((c, span))
            continue
        if not row_ids:
            auxiliary(("objective",), pending)
            pending = []
        group = roots[c.id]
        if len(group) != c.size:
            raise ValueError("Unexpected DNLP expansion of a source row")
        if group[0][0] != "thermal":
            auxiliary(group[0], pending)
        else:
            if len(pending) != (0 if batched else 2):
                raise ValueError("Unexpected rating auxiliary inventory")
            seen = {v.id for v in c.variables()}
            for i, (definition, locations) in enumerate(pending):
                v, rhs = definition.args
                rating = ratings[group[0][1]]
                if (not isinstance(definition, cp.constraints.Equality) or not isinstance(v, cp.Variable)
                        or not rhs.is_constant() or v.id not in seen or v.id in variables
                        or not np.array_equal(rhs.value, np.full(v.shape, rating))):
                    raise ValueError("Unmatched coordinate is not a fixed branch rating")
                variables[v.id] = ("rating", group[0], i, v.shape)
                removed.append((v.id, list(locations), rating))
        pending = []
        row_ids.extend(zip(span, group, strict=True))
    if pending or offset != len(bounds.cl) or set(variables) != {v.id for v in bounds.main_var}:
        raise ValueError("Unexplained native coordinates or constraints")

    col_ids, slices = [], {}
    offset = 0
    for var in bounds.main_var:
        span = list(range(offset, offset + var.size))
        slices[var.id] = span
        offset += var.size
        if variables[var.id][0] != "rating":
            col_ids.extend((at, (variables[var.id], i)) for i, at in enumerate(span))
    x0 = bounds.x0.copy()
    dropped, fixed_cols = set(), set()
    if fixed is not None:
        dropped, fixed_cols = set(fixed.dropped), set(fixed.fixed)
        x0[fixed.fixed] = fixed.values
    for var_id, rows, rating in removed:
        cols = slices[var_id]
        if (set(rows) & dropped or set(cols) & fixed_cols or len(rows) != len(cols)
                or not np.all(x0[cols] == rating) or not np.all(bounds.cl[rows] == 0)
                or not np.all(bounds.cu[rows] == 0) or not np.all(bounds.lb[cols] <= rating)
                or not np.all(bounds.ub[cols] >= rating)):
            raise ValueError("The archived start does not satisfy a removed rating definition")

    def ordered(pairs):
        tagged = sorted((json.dumps(tag, separators=(",", ":")), index) for index, tag in pairs)
        names, indices = zip(*tagged, strict=True)
        if len(set(names)) != len(names):
            raise ValueError("DNLP coordinate identities are not unique")
        return names, list(indices)

    names_x, cx = ordered(col_ids)
    names_g, cg = ordered(row_ids)
    # Fixed device boxes are affected by preparation on both sides; record
    # their membership in addition to the authoritative projected start.
    h = sha256(json.dumps([names_x, names_g]).encode())
    for values in (x0[cx], bounds.lb[cx], bounds.ub[cx], bounds.cl[cg], bounds.cu[cg],
                   [c in fixed_cols for c in cx], [r in dropped for r in cg]):
        values = np.array(values, dtype="<f8")
        values[values == 0] = 0.
        if np.isnan(values).any():
            raise ValueError("Nonfinite coordinate evidence")
        h.update(values.tobytes())
    actual = [data[n] for n in ("x0", "lb", "ub", "cl", "cu")]
    expected = [x0, bounds.lb, bounds.ub, bounds.cl, bounds.cu]
    if fixed is not None:
        expected = [v[fixed.free if i < 3 else fixed.kept] for i, v in enumerate(expected)]
    if not all(np.array_equal(a, b) for a, b in zip(actual, expected, strict=True)):
        raise ValueError("Actual prepared IPOPT bounds/start do not match the reduced layout")
    return dict(common_sha256=h.hexdigest(), rating_coordinates=sum(len(rows) for _, rows, _ in removed),
                variables=len(actual[0]), rows=len(actual[3]))


def ordered_handoff(receipt, data, fixed, attrs, *, include_start=True):
    """Verify the bound arm-local order after timing, without walking its graph."""
    known = {v.id: v.name() for v in attrs.variables()}
    names = [(known.get(v.id), v.shape) for v in data["_bounds"].main_var]
    digest = sha256(json.dumps(names, separators=(",", ":")).encode())
    fields = ("x0", "lb", "ub", "cl", "cu")
    if not all(np.array_equal(receipt[k], data[k]) for k in fields):
        raise ValueError("Actual IPOPT entry altered the observed start or bounds")
    for key in fields if include_start else fields[1:]:
        array = np.asarray(receipt[key], dtype="<f8")
        digest.update(array.size.to_bytes(8, "little"))
        digest.update(array.tobytes())
    for indices in ((), ()) if fixed is None else (fixed.free, fixed.kept):
        array = np.asarray(indices, dtype="<i8")
        digest.update(array.size.to_bytes(8, "little"))
        digest.update(array.tobytes())
    return digest.hexdigest()
