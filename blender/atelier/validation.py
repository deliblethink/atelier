"""Marketplace validation checks that can run in Blender (no bpy).

Mirrors the accessory checks of Roblox's UGC validation system, including the
"Visualization checks" (``Measure_*``) of the Visualizing UGC Validation beta:
https://create.roblox.com/docs/marketplace/validation-system#visualization-checks

Thresholds are the defaults Roblox documents (Dec 2026). Where Roblox publishes no
number, the check reports the raw value as a warning instead of guessing a limit.
Roblox's 0-100 asset quality scores use unpublished formulas, so Atelier reports
the percentages those scores are built from. Studio's validation stays the authority.

Everything here works on plain data (:class:`MeshData`) so it is unit tested
outside Blender; ``validate.py`` builds the data and does the BVH queries.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from .checks import Issue
from .constants import BODY_PARTS

Vec3 = tuple[float, float, float]
Vec2 = tuple[float, float]

# ---------------------------------------------------------------------------
# Documented limits
# ---------------------------------------------------------------------------
MAX_TEXTURE_SIZE = 2048  # layered + rigid accessory specifications
RECOMMENDED_TEXTURE_SIZES = (512, 1024)  # Measure_Texture_Resolution
MAX_BONES_PER_VERTEX = 4  # layered accessory specifications
CAGE_MAX_DISTANCE = 0.60  # Measure_Cage_Mesh_Distance, studs
CAGE_MAX_INSIDE_PERCENT = 30.0  # Measure_Cage_Mesh_Distance
CAGE_MAX_INCORRECT_UVS = 100  # Measure_Cage_UV
CAGE_MIN_RELEVANT_PERCENT = 10.0  # Measure_Cage_Relevancy
MESH_MAX_OUTSIDE_CAGE_PERCENT = 65.0  # Measure_Mesh_Outside_OuterCage
MAX_SELF_INTERSECTION_PERCENT = 20.0  # Measure_Triangle_Intersection (warning for accessories)
MAX_DISCONNECTED_COMPONENTS = 10  # Measure_Mesh_Island_Volume (heads/bodies; advisory here)

# Tolerances (Roblox doesn't publish its epsilons).
ZERO_AREA = 1e-9  # stud^2
UV_ZERO_AREA = 1e-12
SIMILAR_VERTEX_DISTANCE = 1e-4  # studs
CAGE_MOVED_DISTANCE = 1e-4  # studs; outer-cage vertex counts as "modified" beyond this
UV_TOLERANCE = 1e-4

# R15 joints a layered accessory may be skinned to.
R15_BONES = frozenset(BODY_PARTS) | {"Root", "HumanoidRootNode", "HumanoidRootPart"}

# Maximum mesh size in studs, centred on the attachment point, as
# (width X, height Y, depth Z) or per-axis (negative, positive) extents when the
# box is not centred. Roblox axes: Y up, front = -Z. Rigid sizes depend on body
# scale. Source: layered/rigid accessory specifications.
LAYERED_MAX_SIZE = {
    "TShirt": (8, 8, 8),
    "Shirt": (8, 8, 8),
    "Sweater": (8, 8, 8),
    "Jacket": (8, 8, 8),
    "Pants": (8, 8, 8),
    "Shorts": (8, 8, 8),
    "DressSkirt": (8, 8, 8),
}

# Not centred: ((down, up), (front, behind)) for Y and Z.
RIGID_MAX_SIZE: dict[str, dict[str, tuple]] = {
    "Normal": {
        "Hat": (1.87, 2.5, 1.87),
        "Hair": (1.87, (1.875, 1.25), (0.9375, 1.25)),
        "Face": (1.87, 1.25, 1.25),
        "Neck": (2.95, 3.68, 2.16),
        "Shoulder:NeckAttachment": (6.90, 3.68, 3.24),
        "Shoulder:Collar": (2.95, 3.68, 3.24),
        "Shoulder:Shoulder": (2.67, 4.40, 3.09),
        "Front": (2.95, 3.68, 3.24),
        "Back": (9.86, 8.59, (1.623, 3.246)),
        "Waist": (3.94, (2.457, 1.842), 7.57),
    },
    "Slender": {
        "Hat": (1.78, 2.5, 1.78),
        "Hair": (1.78, (1.875, 1.25), (1.892, 1.189)),
        "Face": (1.78, 1.25, 1.18),
        "Neck": (2.59, 3.39, 1.92),
        "Shoulder:NeckAttachment": (6.05, 3.39, 2.88),
        "Shoulder:Collar": (2.59, 3.39, 2.88),
        "Shoulder:Shoulder": (2.37, 3.96, 2.75),
        "Front": (2.59, 3.39, 2.88),
        "Back": (8.64, 7.91, (1.443, 2.886)),
        "Waist": (3.76, (1.885, 1.414), 6.73),
    },
    "Classic": {
        "Hat": (3, 4, 3),
        "Hair": (3, (3, 2), (1.5, 2)),
        "Face": (3, 2, 2),
        "Neck": (3, 3, 2),
        "Shoulder:NeckAttachment": (7, 3, 3),
        "Shoulder:Collar": (3, 3, 3),
        "Shoulder:Shoulder": (3, 3, 3),
        "Front": (3, 3, 3),
        "Back": (10, 7, (1.5, 3)),
        "Waist": (4, (2, 1.5), 7),
    },
}

BODY_SCALE = {"RTHRO": "Normal", "RTHRO_SLENDER": "Slender", "CLASSIC": "Classic"}


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
@dataclass
class MeshData:
    """World-space mesh in studs, Blender axes (Z up, front = -Y)."""

    name: str
    verts: list[Vec3]
    polys: list[tuple[int, ...]]
    tris: list[tuple[int, int, int]] = field(default_factory=list)
    tri_polys: list[int] = field(default_factory=list)  # polygon index of each triangle
    tri_uvs: list[tuple[Vec2, Vec2, Vec2]] | None = None  # first UV map, per triangle corner
    corner_uvs: list[Vec2] | None = None  # first UV map, per polygon corner, in polygon order
    vertex_colors: list[tuple[float, float, float, float]] | None = None  # any colour attribute, flattened
    weights: list[dict[str, float]] | None = None  # per vertex bone -> weight, None if not skinned

    def __post_init__(self):
        if not self.tris:
            for pi, p in enumerate(self.polys):
                for k in range(1, len(p) - 1):
                    self.tris.append((p[0], p[k], p[k + 1]))
                    self.tri_polys.append(pi)


@dataclass
class Texture:
    name: str
    width: int
    height: int
    role: str = "color"  # color | normal | metalness | roughness | emission | other


@dataclass
class SpatialMetrics:
    """Results of BVH queries done by ``validate.py`` (indices refer to its MeshData)."""

    render_outside_outer: list[int] | None = None  # render verts outside the outer cage
    render_inside_inner: list[int] | None = None  # render verts inside the inner cage
    cage_moved: list[int] | None = None  # outer cage verts that differ from the inner cage
    cage_moved_distance: list[float] | None = None  # distance to render mesh, per moved vert
    cage_moved_inside: list[int] | None = None  # moved verts that are inside the render mesh
    self_intersecting: dict[str, list[int]] = field(default_factory=dict)  # mesh name -> triangle indices


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def tri_area(a: Vec3, b: Vec3, c: Vec3) -> float:
    x, y, z = _cross(_sub(b, a), _sub(c, a))
    return 0.5 * math.sqrt(x * x + y * y + z * z)


def uv_area(a: Vec2, b: Vec2, c: Vec2) -> float:
    return 0.5 * abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]))


def pct(n: int, total: int) -> float:
    return 100.0 * n / total if total else 0.0


def _fmt(p: float) -> str:
    return f"{p:.1f}" if p >= 0.1 or p == 0 else f"{p:.2g}"


def edge_faces(polys: list[tuple[int, ...]]) -> dict[tuple[int, int], list[int]]:
    out: dict[tuple[int, int], list[int]] = defaultdict(list)
    for pi, p in enumerate(polys):
        n = len(p)
        for k in range(n):
            a, b = p[k], p[(k + 1) % n]
            out[(a, b) if a < b else (b, a)].append(pi)
    return out


def islands(n_verts: int, polys: list[tuple[int, ...]]) -> list[list[int]]:
    """Connected components (as vertex lists) over polygon connectivity; loose verts are their own island."""
    parent = list(range(n_verts))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for p in polys:
        r = find(p[0])
        for v in p[1:]:
            rv = find(v)
            if rv != r:
                parent[rv] = r
    groups: dict[int, list[int]] = defaultdict(list)
    for v in range(n_verts):
        groups[find(v)].append(v)
    return sorted(groups.values(), key=len, reverse=True)


def similar_vertices(verts: list[Vec3], eps: float = SIMILAR_VERTEX_DISTANCE) -> list[int]:
    """Vertices within ``eps`` of another vertex (grid hash, exact distance test)."""
    cell: dict[tuple[int, int, int], list[int]] = defaultdict(list)
    inv = 1.0 / eps
    for i, v in enumerate(verts):
        cell[(math.floor(v[0] * inv), math.floor(v[1] * inv), math.floor(v[2] * inv))].append(i)
    out = set()
    eps2 = eps * eps
    for (cx, cy, cz), members in cell.items():
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    other = cell.get((cx + dx, cy + dy, cz + dz))
                    if not other:
                        continue
                    for i in members:
                        vi = verts[i]
                        for j in other:
                            if j <= i:
                                continue
                            vj = verts[j]
                            d = (vi[0] - vj[0]) ** 2 + (vi[1] - vj[1]) ** 2 + (vi[2] - vj[2]) ** 2
                            if d <= eps2:
                                out.add(i)
                                out.add(j)
    return sorted(out)


def to_roblox(v: Vec3) -> Vec3:
    """Blender (Z up, front -Y) offset -> Roblox (Y up, front -Z) offset; matches geometry.blender_to_roblox_vector."""
    return (-v[0], v[2], v[1])


def size_limit(kind: str, accessory_type: str, attachment: str, body_type: str) -> tuple | None:
    """Per-axis (neg, pos) limits in Roblox axes relative to the attachment, or None if unknown."""
    if kind == "layered":
        raw = LAYERED_MAX_SIZE.get(accessory_type)
    else:
        table = RIGID_MAX_SIZE.get(BODY_SCALE.get(body_type, "Normal"), {})
        key = accessory_type
        if accessory_type == "Shoulder":
            if attachment == "NeckAttachment":
                key = "Shoulder:NeckAttachment"
            elif "Collar" in attachment:
                key = "Shoulder:Collar"
            else:
                key = "Shoulder:Shoulder"
        raw = table.get(key)
    if raw is None:
        return None
    return tuple(axis if isinstance(axis, tuple) else (axis / 2, axis / 2) for axis in raw)


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def check_mesh(m: MeshData, kind: str, is_cage: bool = False) -> list[Issue]:
    """Topology / UV / colour / skinning checks for one mesh."""
    issues: list[Issue] = []
    nv, nt = len(m.verts), len(m.tris)
    if nv == 0 or nt == 0:
        return [Issue("ERROR", f"{m.name} has no triangles.", code="Mesh", target=m.name)]

    def add(level, msg, code, domain=None, idx=None):
        issues.append(Issue(level, msg, code=code, target=m.name, domain=domain, indices=tuple(idx or ())))

    # Zero-area triangles (blocking) -> Measure_Degen_Triangles
    degen = [i for i, t in enumerate(m.tris) if tri_area(m.verts[t[0]], m.verts[t[1]], m.verts[t[2]]) <= ZERO_AREA]
    if degen:
        faces = sorted({m.tri_polys[i] for i in degen})
        add(
            "ERROR",
            f"{m.name} has {len(degen)} zero-area triangles ({_fmt(pct(len(degen), nt))}%). Merge or dissolve them.",
            "Measure_Degen_Triangles",
            "FACE",
            faces,
        )

    if not is_cage:
        ef = edge_faces(m.polys)
        boundary = [e for e, f in ef.items() if len(f) == 1]
        nonman = [e for e, f in ef.items() if len(f) > 2]
        if boundary:
            add(
                "WARNING",
                f"{m.name} is not watertight: {len(boundary)} open edges ({_fmt(pct(len(boundary), len(ef)))}% boundary edges). Fill or cap the holes.",
                "Measure_Mesh_Watertight",
                "VERT",
                sorted({v for e in boundary for v in e}),
            )
        if nonman:
            add(
                "WARNING",
                f"{m.name} has {len(nonman)} non-manifold edges (shared by 3+ faces). Remove internal faces.",
                "Measure_Mesh_Manifold",
                "VERT",
                sorted({v for e in nonman for v in e}),
            )
        ngons = [i for i, p in enumerate(m.polys) if len(p) > 4]
        if ngons:
            add("WARNING", f"{m.name} has {len(ngons)} faces with 5+ sides; use quads and triangles.", "N-gons", "FACE", ngons)

        isl = islands(nv, m.polys)
        if len(isl) > MAX_DISCONNECTED_COMPONENTS:
            small = [v for comp in isl[MAX_DISCONNECTED_COMPONENTS:] for v in comp]
            add(
                "WARNING",
                f"{m.name} has {len(isl)} disconnected pieces (Roblox allows {MAX_DISCONNECTED_COMPONENTS} on heads and bodies). Remove floating geometry.",
                "Measure_Mesh_Island_Volume",
                "VERT",
                small,
            )

        sim = similar_vertices(m.verts)
        if sim:
            add(
                "WARNING",
                f"{m.name} has {_fmt(pct(len(sim), nv))}% near-duplicate vertices ({len(sim)}). Use Merge by Distance.",
                "Measure_Vertex_Similarity",
                "VERT",
                sim,
            )

        if m.tri_uvs is not None:
            out_uv = {
                m.tri_polys[i]
                for i, uvs in enumerate(m.tri_uvs)
                for u, v in uvs
                if u < -UV_TOLERANCE or u > 1 + UV_TOLERANCE or v < -UV_TOLERANCE or v > 1 + UV_TOLERANCE
            }
            n_out = 0
            if m.corner_uvs is not None:
                n_out = sum(
                    1
                    for u, v in m.corner_uvs
                    if u < -UV_TOLERANCE or u > 1 + UV_TOLERANCE or v < -UV_TOLERANCE or v > 1 + UV_TOLERANCE
                )
            if out_uv:
                total = len(m.corner_uvs) if m.corner_uvs else 3 * nt
                add(
                    "WARNING",
                    f"{m.name} has {_fmt(pct(n_out, total))}% of UVs outside the 0-1 square. Pack all UV islands inside it.",
                    "Measure_UV_Bound",
                    "FACE",
                    sorted(out_uv),
                )
            degen_faces = {m.tri_polys[i] for i in degen}
            zero_uv = sorted(
                {m.tri_polys[i] for i, (a, b, c) in enumerate(m.tri_uvs) if uv_area(a, b, c) <= UV_ZERO_AREA} - degen_faces
            )
            if zero_uv:
                add(
                    "WARNING",
                    f"{m.name} has {len(zero_uv)} faces with zero UV area (collapsed in the UV map).",
                    "UV zero area",
                    "FACE",
                    zero_uv,
                )

        if m.vertex_colors:
            bad = sum(1 for c in m.vertex_colors if min(c) < 0.999)
            if bad:
                add(
                    "ERROR",
                    f"{m.name} has non-white vertex colours. Roblox requires an all-white vertex colour map; remove the colour attribute.",
                    "Vertex colour",
                )

        # Skinning
        if kind == "rigid" and m.weights is not None and any(m.weights):
            add(
                "ERROR",
                f"{m.name} has skinning data; rigid accessories must not. Remove the Armature modifier and vertex groups.",
                "Skinning",
            )
        if kind == "layered":
            if m.weights is None or not any(m.weights):
                add(
                    "WARNING",
                    f"{m.name} isn't skinned to an R15 armature. That's fine only if you enable automatic skinning transfer (WrapLayer.AutoSkin) in Studio.",
                    "Skinning",
                )
            else:
                unweighted = [i for i, w in enumerate(m.weights) if not any(x > 0 for x in w.values())]
                over = [i for i, w in enumerate(m.weights) if sum(1 for x in w.values() if x > 0) > MAX_BONES_PER_VERTEX]
                bones = {b for w in m.weights for b, x in w.items() if x > 0}
                bad_bones = sorted(bones - R15_BONES)
                if unweighted:
                    add(
                        "ERROR",
                        f"{len(unweighted)} vertices of {m.name} have no bone weights; every vertex must be weighted.",
                        "Skinning",
                        "VERT",
                        unweighted,
                    )
                if over:
                    add(
                        "WARNING",
                        f"{len(over)} vertices of {m.name} are weighted to more than {MAX_BONES_PER_VERTEX} bones. Use Limit Total.",
                        "Skinning",
                        "VERT",
                        over,
                    )
                if bad_bones:
                    add(
                        "ERROR",
                        f"{m.name} is skinned to non-R15 bones: {', '.join(bad_bones[:6])}. Only standard R15 joints are allowed.",
                        "Skinning",
                    )
    return issues


def check_size(
    render: MeshData, attachment_pos: Vec3 | None, kind: str, accessory_type: str, attachment: str, body_type: str
) -> list[Issue]:
    limit = size_limit(kind, accessory_type, attachment, body_type)
    if limit is None or attachment_pos is None or not render.verts:
        return []
    rel = [to_roblox(_sub(v, attachment_pos)) for v in render.verts]
    lo = [min(p[i] for p in rel) for i in range(3)]
    hi = [max(p[i] for p in rel) for i in range(3)]
    over = []
    bad: set[int] = set()
    for i, axis in enumerate("XYZ"):
        neg, pos = limit[i]
        if lo[i] < -neg - 1e-4 or hi[i] > pos + 1e-4:
            over.append(f"{axis} {lo[i]:+.2f}..{hi[i]:+.2f} (allowed -{neg:g}..+{pos:g})")
            bad.update(j for j, p in enumerate(rel) if p[i] < -neg or p[i] > pos)
    if not over:
        return []
    scale = "" if kind == "layered" else f" on a {BODY_SCALE.get(body_type, 'Normal')} body"
    return [
        Issue(
            "ERROR",
            f"{render.name} is larger than Roblox allows for {accessory_type}{scale}, measured from the attachment in studs: "
            + "; ".join(over)
            + ".",
            code="Bounding box",
            target=render.name,
            domain="VERT",
            indices=tuple(sorted(bad)),
        )
    ]


def check_cage_uvs(inner: MeshData, outer: MeshData) -> list[Issue]:
    """Measure_Cage_UV: the outer cage must keep the template UVs (taken from the inner cage)."""
    if inner.corner_uvs is None or outer.corner_uvs is None:
        return []
    if len(inner.corner_uvs) != len(outer.corner_uvs):
        return []  # topology mismatch is reported by checks.check_item
    bad_faces = set()
    incorrect = 0
    corner = 0
    for pi, p in enumerate(outer.polys):
        for _ in p:
            a, b = inner.corner_uvs[corner], outer.corner_uvs[corner]
            if abs(a[0] - b[0]) > UV_TOLERANCE or abs(a[1] - b[1]) > UV_TOLERANCE:
                incorrect += 1
                bad_faces.add(pi)
            corner += 1
    if not incorrect:
        return []
    level = "ERROR" if incorrect > CAGE_MAX_INCORRECT_UVS else "WARNING"
    return [
        Issue(
            level,
            f"{outer.name} has {incorrect} UV values that differ from the template (Roblox fails above {CAGE_MAX_INCORRECT_UVS}). Don't edit cage UVs.",
            code="Measure_Cage_UV",
            target=outer.name,
            domain="FACE",
            indices=tuple(sorted(bad_faces)),
        )
    ]


def check_textures(textures: list[Texture]) -> list[Issue]:
    issues = []
    for t in textures:
        if t.role == "emission":
            issues.append(
                Issue(
                    "WARNING",
                    f"Texture {t.name} is used as an emissive map; only Trusted Creator Program members can upload those.",
                    code="Emissive",
                )
            )
        if t.width > MAX_TEXTURE_SIZE or t.height > MAX_TEXTURE_SIZE:
            issues.append(
                Issue(
                    "ERROR",
                    f"Texture {t.name} is {t.width}x{t.height}; Marketplace accessories allow at most {MAX_TEXTURE_SIZE}x{MAX_TEXTURE_SIZE}.",
                    code="Texture resolution",
                )
            )
        elif t.width != t.height or t.width not in RECOMMENDED_TEXTURE_SIZES:
            pow2 = t.width & (t.width - 1) == 0 and t.height & (t.height - 1) == 0
            hint = "" if pow2 else " and isn't a power of two"
            issues.append(
                Issue(
                    "WARNING",
                    f"Texture {t.name} is {t.width}x{t.height}{hint}; Roblox scores 512x512 or 1024x1024 highest.",
                    code="Measure_Texture_Resolution",
                )
            )
    return issues


def check_spatial(render: MeshData | None, inner: MeshData | None, outer: MeshData | None, s: SpatialMetrics) -> list[Issue]:
    issues: list[Issue] = []
    if render is not None and s.render_outside_outer is not None and outer is not None:
        n = len(s.render_outside_outer)
        p = pct(n, len(render.verts))
        if n:
            level = "ERROR" if p > MESH_MAX_OUTSIDE_CAGE_PERCENT else "WARNING"
            issues.append(
                Issue(
                    level,
                    f"{_fmt(p)}% of {render.name}'s vertices are outside the outer cage (Roblox fails above {MESH_MAX_OUTSIDE_CAGE_PERCENT:g}%). Push the outer cage out over them.",
                    code="Measure_Mesh_Outside_OuterCage",
                    target=render.name,
                    domain="VERT",
                    indices=tuple(s.render_outside_outer),
                )
            )
    if render is not None and s.render_inside_inner:
        n = len(s.render_inside_inner)
        issues.append(
            Issue(
                "WARNING",
                f"{_fmt(pct(n, len(render.verts)))}% of {render.name}'s vertices are inside the inner cage (the body), so they will clip.",
                code="Inner cage intersection",
                target=render.name,
                domain="VERT",
                indices=tuple(s.render_inside_inner),
            )
        )
    if outer is not None and s.cage_moved is not None:
        moved = s.cage_moved
        if not moved:
            issues.append(
                Issue(
                    "WARNING",
                    f"{outer.name} is identical to the inner cage. Move the outer cage out to cover the clothing.",
                    code="Measure_Cage_Mesh_Distance",
                    target=outer.name,
                )
            )
        elif s.cage_moved_distance is not None:
            dist = s.cage_moved_distance
            far = [v for v, d in zip(moved, dist, strict=True) if d > CAGE_MAX_DISTANCE]
            mx = max(dist)
            if far:
                issues.append(
                    Issue(
                        "ERROR",
                        f"{outer.name} is too far from the mesh: max distance {mx:.2f} studs, allowed {CAGE_MAX_DISTANCE:.2f}. {len(far)} moved cage vertices are too far out.",
                        code="Measure_Cage_Mesh_Distance",
                        target=outer.name,
                        domain="VERT",
                        indices=tuple(far),
                    )
                )
            inside = s.cage_moved_inside or []
            p_in = pct(len(inside), len(moved))
            if inside:
                issues.append(
                    Issue(
                        "ERROR" if p_in > CAGE_MAX_INSIDE_PERCENT else "WARNING",
                        f"{_fmt(p_in)}% of the moved outer cage vertices are inside the mesh (Roblox fails above {CAGE_MAX_INSIDE_PERCENT:g}%). Pull them outward.",
                        code="Measure_Cage_Mesh_Distance",
                        target=outer.name,
                        domain="VERT",
                        indices=tuple(inside),
                    )
                )
            relevant = len(moved) - len(far)
            p_rel = pct(relevant, len(moved))
            if far:
                issues.append(
                    Issue(
                        "ERROR" if p_rel < CAGE_MIN_RELEVANT_PERCENT else "WARNING",
                        f"{_fmt(100 - p_rel)}% of the moved outer cage vertices don't cover the accessory (Roblox fails when under {CAGE_MIN_RELEVANT_PERCENT:g}% cover it). Move them back to the inner cage position.",
                        code="Measure_Cage_Relevancy",
                        target=outer.name,
                        domain="VERT",
                        indices=tuple(far),
                    )
                )
    for name, tris in s.self_intersecting.items():
        mesh = next((m for m in (render, inner, outer) if m is not None and m.name == name), None)
        if mesh is None or not tris:
            continue
        p = pct(len(tris), len(mesh.tris))
        issues.append(
            Issue(
                "WARNING",
                f"{name} has {_fmt(p)}% self-intersecting faces (Roblox flags above {MAX_SELF_INTERSECTION_PERCENT:g}%; it blocks bodies and heads, warns for accessories).",
                code="Measure_Triangle_Intersection",
                target=name,
                domain="FACE",
                indices=tuple(sorted({mesh.tri_polys[i] for i in tris})),
            )
        )
    return issues


def validate(
    kind: str,
    accessory_type: str,
    attachment: str,
    body_type: str,
    render: MeshData | None,
    inner: MeshData | None = None,
    outer: MeshData | None = None,
    attachment_pos: Vec3 | None = None,
    textures: list[Texture] | None = None,
    spatial: SpatialMetrics | None = None,
) -> list[Issue]:
    """All Blender-side Marketplace checks for one item."""
    issues: list[Issue] = []
    if render is not None:
        issues += check_mesh(render, kind)
        issues += check_size(render, attachment_pos, kind, accessory_type, attachment, body_type)
    if kind == "layered":
        for c in (inner, outer):
            if c is not None:
                issues += check_mesh(c, kind, is_cage=True)
        if inner is not None and outer is not None:
            issues += check_cage_uvs(inner, outer)
    issues += check_textures(textures or [])
    if spatial is not None:
        issues += check_spatial(render, inner, outer, spatial)
    return issues
