"""Pre-export checks on a plain snapshot of an item (no bpy).

These catch the common reasons an FBX fails Studio import or the Accessory Fitting
Tool. Studio's UGC validation stays the authority.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .constants import INNER_CAGE_SUFFIX, MAX_TRIANGLES_LAYERED, MAX_TRIANGLES_RIGID, OUTER_CAGE_SUFFIX

TEMPLATE_CAGE_VERTS = 1358  # vertex count of Roblox's clothing cage template (Rthro mannequins)
# The Classic mannequin's clothing cage template has 1362 vertices.
TEMPLATE_CAGE_VERT_COUNTS = (TEMPLATE_CAGE_VERTS, 1362)


@dataclass
class MeshInfo:
    name: str
    verts: int
    faces: int
    tris: int
    uv_layers: int
    transforms_applied: bool = True
    uv_signature: int | None = None  # hash of UV coordinates, used to compare cages


@dataclass
class ItemSnapshot:
    name: str
    kind: str  # "layered" | "rigid"
    render_meshes: list[MeshInfo] = field(default_factory=list)
    inner_cage: MeshInfo | None = None
    outer_cage: MeshInfo | None = None
    has_attachment_marker: bool = False


@dataclass
class Issue:
    level: str  # "ERROR" | "WARNING"
    message: str
    code: str = ""  # Roblox check name where there is one, e.g. "Measure_Mesh_Watertight"
    target: str | None = None  # object the issue is on, for "Show" in the UI
    domain: str | None = None  # "VERT" | "FACE": what ``indices`` refers to
    indices: tuple[int, ...] = ()

    def __str__(self) -> str:
        return f"{self.level}: {self.message}"


def check_item(item: ItemSnapshot) -> list[Issue]:
    issues: list[Issue] = []

    def err(msg: str) -> None:
        issues.append(Issue("ERROR", msg))

    def warn(msg: str) -> None:
        issues.append(Issue("WARNING", msg))

    if not item.name or not item.name.replace("_", "").isalnum():
        err(f"Item name {item.name!r} should only use letters, digits and underscores.")

    if not item.render_meshes:
        err("No render mesh. Add your accessory mesh to the item's collection.")
    elif len(item.render_meshes) > 1:
        err("Accessories must be a single mesh; join these first: " + ", ".join(m.name for m in item.render_meshes))

    limit = MAX_TRIANGLES_LAYERED if item.kind == "layered" else MAX_TRIANGLES_RIGID
    for m in item.render_meshes:
        if m.name != item.name:
            warn(f"Render mesh {m.name!r} will be renamed to {item.name!r} on export.")
        if m.tris > limit:
            err(f"{m.name} has {m.tris} triangles; the limit is {limit}.")
        if m.uv_layers == 0:
            err(f"{m.name} has no UV map.")
        if not m.transforms_applied:
            warn(f"{m.name} has unapplied rotation/scale; apply transforms before export.")

    if item.kind == "layered":
        for label, cage, suffix in (("inner", item.inner_cage, INNER_CAGE_SUFFIX), ("outer", item.outer_cage, OUTER_CAGE_SUFFIX)):
            if cage is None:
                err(f"Missing {label} cage ({item.name}{suffix}).")
                continue
            if cage.name != item.name + suffix:
                warn(f"{label.title()} cage {cage.name!r} will be renamed to {item.name + suffix!r} on export.")
            if cage.uv_layers == 0:
                err(f"{cage.name} has no UV map; cages must keep the template UVs.")
            if cage.verts not in TEMPLATE_CAGE_VERT_COUNTS:
                warn(
                    f"{cage.name} has {cage.verts} vertices; Roblox's templates have 1358 (Rthro) or 1362 (Classic). "
                    "Don't add or delete cage vertices."
                )
            if not cage.transforms_applied:
                warn(f"{cage.name} has unapplied rotation/scale.")
        inner, outer = item.inner_cage, item.outer_cage
        if inner and outer:
            if (inner.verts, inner.faces) != (outer.verts, outer.faces):
                err("Inner and outer cages must have identical topology.")
            elif inner.uv_signature is not None and inner.uv_signature != outer.uv_signature:
                err("Inner and outer cage UVs differ; both must keep the template UVs.")
    elif item.inner_cage or item.outer_cage:
        warn("Rigid accessories don't use cages; they will not be exported.")

    if not item.has_attachment_marker:
        warn("No attachment marker; Studio will place the attachment at the mesh origin.")
    return issues


def has_errors(issues: list[Issue]) -> bool:
    return any(i.level == "ERROR" for i in issues)
