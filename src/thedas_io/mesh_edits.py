"""Keep MSH rows attached to the right Blender corners after local edits."""

from collections import Counter, defaultdict
from typing import Any


def ordered_rows(
    original: list, live: list, mapping: list | range, data: Any = None, uvs: dict | None = None
) -> list | None:
    """Match an oriented triangle permutation without sorting or reversing a face."""
    if len(original) != len(live):
        return None
    projected = [tuple(mapping[r] for r in tri) for tri in original]
    if projected == live:
        return original
    lookup: dict[tuple, Counter] = defaultdict(Counter)
    for tri, rows in zip(projected, original):
        if len(set(tri)) != 3:
            return None
        shift = tri.index(min(tri))
        lookup[tri[shift:] + tri[:shift]][tuple(rows[shift:] + rows[:shift])] += 1
    result = []
    for i, tri in enumerate(live):
        if len(tri) != 3:
            return None
        shift = tri.index(min(tri))
        choices = lookup[tri[shift:] + tri[:shift]]
        if not choices:
            return None
        if len(choices) == 1:
            rows = next(iter(choices))
        else:
            # Welded cards can share all three positions but have distinct UVs.
            # Only use a unique match, never resolve an ambiguity by queue order.
            if data is None or not uvs or len(data.uv_layers) < len(uvs):
                return None
            start = data.polygons[i].loop_start
            layers = [coords for _, coords in sorted(uvs.items())]
            matches = [
                candidate
                for candidate in choices
                if all(
                    abs(a - b) <= 1e-6
                    for k, coords in enumerate(layers)
                    for j, r in enumerate(candidate)
                    for a, b in zip(data.uv_layers[k].data[start + (j + shift) % 3].uv, coords[r])
                )
            ]
            if len(matches) != 1:
                return None
            rows = matches[0]
        choices[rows] -= 1
        if not choices[rows]:
            del choices[rows]
        result.append(rows[-shift:] + rows[:-shift])
    return result


def corner_splits(data: Any, decoded: dict, state: dict) -> dict:
    """Group new seams by the ORIGINAL row, never by position alone.

    Only rows used with different values need copies. Keep the unedited side
    at its old index even if Blender visits the edited corner first.
    """
    layers = [data.uv_layers[i].data for i in range(len(decoded["uvs"]))]
    normals = state.get("normals")
    corners = getattr(data, "corner_normals", None) if normals and decoded["normals"] else None
    if not layers and corners is None:
        return {}
    distinct: dict[int, dict] = {}
    for i, face in enumerate(data.polygons):
        for j, r in enumerate(state["triangles"][i]):
            li = face.loop_start + j
            uv = tuple(tuple(layer[li].uv) for layer in layers)
            # Blender's custom normals have small per-loop storage differences.
            # Do not let those create a separate row for every single corner.
            normal = None
            if corners is not None:
                vec = tuple(corners[li].vector)[:3]
                source = decoded["normals"][r]
                if (
                    any(source)
                    and 0.81 < sum(x * x for x in vec) < 1.21
                    and any(abs(a - b) > 0.02 for a, b in zip(vec, source))
                ):
                    normal = tuple(round(v, 4) for v in vec)
            key = (uv, normal)
            distinct.setdefault(r, {}).setdefault(key, []).append(li)
    return {r: sides for r, sides in distinct.items() if len(sides) > 1}


def separate_corners(data: Any, decoded: dict, state: dict, splits: dict) -> dict:
    """Clone individual rows, retaining every unknown byte of the original on write."""
    rows = list(range(decoded["vert_count"]))
    faces = [list(t) for t in state["triangles"]]
    loops = {
        li: (i, j)
        for i, poly in enumerate(data.polygons)
        for j, li in enumerate(range(poly.loop_start, poly.loop_start + 3))
    }
    uvs = [list(layer) for layer in state["uvs"]]
    normal = list(state["normals"]) if state.get("normals") else None
    originals = [v for _, v in sorted(decoded["uvs"].items())]
    for r, groups in splits.items():

        def edited(key: tuple, r: int = r) -> bool:
            coords, norm = key
            return norm is not None or any(
                abs(a - b) > 1e-6
                for pair, src in zip(coords, originals)
                for a, b in zip(pair, src[r])
            )

        for side, key in enumerate(sorted(groups, key=edited)):
            new = r if not side else len(rows)
            values, _ = key
            if side:
                rows.append(r)
            for layer, uv in zip(uvs, values):
                if side:
                    layer.append(uv)
                else:
                    layer[r] = uv
            if normal is not None:
                v = tuple(data.corner_normals[groups[key][0]].vector)[:3]
                if side:
                    normal.append(v)
                else:
                    normal[r] = v
            for li in groups[key]:
                i, j = loops[li]
                faces[i][j] = new
    result = {
        **state,
        "triangles": [tuple(t) for t in faces],
        "uvs": uvs,
        "normals": normal,
        "source_rows": rows,
    }
    for name in ("positions", "weights", "colors"):
        if state.get(name):
            result[name] = [state[name][r] for r in rows]
    if state.get("frames"):
        result["frames"] = {k: [a[r] for r in rows] for k, a in state["frames"].items()}
    return result
