"""Simulate half-precision texture coordinates in file space, after the V flip."""

from collections import defaultdict
from itertools import combinations, product
from typing import Any

import numpy as np


def file_uvs(coords: np.ndarray) -> np.ndarray:
    uv = np.array(coords, dtype=np.float64, copy=True)
    uv[..., 1] = 1.0 - uv[..., 1]
    return uv


def _areas(uv: np.ndarray) -> np.ndarray:
    a = uv[:, 1] - uv[:, 0]
    b = uv[:, 2] - uv[:, 0]
    return a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]


def classify(uv: np.ndarray, triangles: np.ndarray) -> dict[str, np.ndarray]:
    """Triangle indices, separated by cause. A mirrored island is fine."""
    with np.errstate(over="ignore", invalid="ignore"):
        full = uv[triangles]
        packed = full.astype(np.float16).astype(np.float64)
        src = _areas(full)
        dst = _areas(packed)
        valid = np.isfinite(src) & np.isfinite(dst)
        return {
            "invalid": np.flatnonzero(~valid),
            "already flat": np.flatnonzero(valid & (src == 0)),
            "collapsed": np.flatnonzero(valid & (src != 0) & (dst == 0)),
            "flipped": np.flatnonzero(valid & (src * dst < 0)),
        }


def describe(issues: dict[str, np.ndarray]) -> str:
    return ", ".join(f"{len(ids)} {label}" for label, ids in issues.items() if len(ids))


def mesh_uvs(data: Any, layer: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """One coordinate per loop and Blender's actual triangulation of the cage."""
    data.calc_loop_triangles()
    n = len(data.loops)
    uv = np.empty(n * 2, dtype=np.float32)
    data.uv_layers[layer].data.foreach_get("uv", uv)
    verts = np.empty(n, dtype=np.int32)
    data.loops.foreach_get("vertex_index", verts)
    tris = np.empty(3 * len(data.loop_triangles), dtype=np.int32)
    data.loop_triangles.foreach_get("loops", tris)
    polys = np.empty(len(data.loop_triangles), dtype=np.int32)
    data.loop_triangles.foreach_get("polygon_index", polys)
    return file_uvs(uv.reshape(-1, 2)), verts, tris.reshape(-1, 3), polys


def _neighbours(p: np.ndarray) -> list[np.ndarray]:
    """Change one component by one representable step. Never cross an atlas tile."""
    result = []
    for axis in (0, 1):
        for direction in (-np.inf, np.inf):
            with np.errstate(over="ignore"):
                value = float(np.nextafter(np.float16(p[axis]), np.float16(direction)))
            if not np.isfinite(value) or not np.floor(p[axis]) <= value <= np.ceil(p[axis]):
                continue
            # Try just over the rounding threshold first. Use Blender's
            # float32 grid, including its inverted V, to make this reproducible.
            midpoint = (float(np.float16(p[axis])) + value) * 0.5
            if axis:
                edge = 1.0 - float(
                    np.nextafter(np.float32(1.0 - midpoint), np.float32(1.0 - value))
                )
            else:
                edge = float(np.nextafter(np.float32(midpoint), np.float32(value)))
            for candidate in (edge, value):
                q = p.copy()
                q[axis] = candidate
                q[1] = 1.0 - float(np.float32(1.0 - q[1]))
                if np.float16(q[axis]) == value and np.floor(p[axis]) <= q[axis] <= np.ceil(
                    p[axis]
                ):
                    result.append(q)
    return result


def repair(
    uv: np.ndarray, vertices: np.ndarray, triangles: np.ndarray, allowed: np.ndarray
) -> np.ndarray:
    """Return a repaired copy. Move connected UV corners together or skip them.

    Only try triangles damaged by rounding. Require all incident triangles to
    retain their source orientation both before and after packing. Existing
    degeneracies have no trustworthy orientation, so leave those alone.
    """
    result = uv.copy()
    issues = classify(uv, triangles)
    targets = np.union1d(issues["collapsed"], issues["flipped"])
    if not len(targets):
        return result
    groups: dict[tuple, list[int]] = defaultdict(list)
    keys = [(int(v), u, w) for v, (u, w) in zip(vertices, uv)]
    for li, key in enumerate(keys):
        groups[key].append(li)
    adjacent: dict[tuple, set[int]] = defaultdict(set)
    for i, tri in enumerate(triangles):
        for li in tri:
            adjacent[keys[li]].add(i)
    with np.errstate(invalid="ignore"):
        signs = np.sign(_areas(uv[triangles]))
    for i in targets:
        if not allowed[i]:
            continue
        if not any(map(len, classify(result, triangles[i : i + 1]).values())):
            continue
        # Some narrow wedges cannot move any one corner safely. Try two
        # only if no single move preserves all the neighbouring triangles.
        choices = {}
        for li in triangles[i]:
            key = keys[li]
            if allowed[sorted(adjacent[key])].all() and np.array_equal(result[li], uv[li]):
                choices[key] = _neighbours(uv[li])
        for count in (1, 2):
            best = None
            for subset in combinations(choices, count):
                near = sorted(set().union(*(adjacent[k] for k in subset)))
                want = signs[near]
                if not np.all(np.abs(want) == 1):
                    continue
                for points in product(*(choices[k] for k in subset)):
                    cost = sum(
                        float(np.linalg.norm(point - uv[groups[k][0]]))
                        for k, point in zip(subset, points)
                    )
                    if best is not None and cost >= best[0]:
                        continue
                    for k, point in zip(subset, points):
                        result[groups[k]] = point
                    local = result[triangles[near]]
                    for k in subset:
                        result[groups[k]] = uv[groups[k]]
                    with np.errstate(over="ignore", invalid="ignore"):
                        after = local.astype(np.float16).astype(np.float64)
                        if (
                            np.isfinite(after).all()
                            and (_areas(local) * want > 0).all()
                            and (_areas(after) * want > 0).all()
                        ):
                            best = (cost, subset, points)
            if best is not None:
                for key, point in zip(best[1], best[2]):
                    result[groups[key]] = point
                break
    return result
