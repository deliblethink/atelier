"""R15 armature and skin weights for the reference body, and skinning items to it.

Source of the rig and weights: Roblox's rigged reference character Roxie
(``Roxie-HigherFidelity.zip``). Checked in December 2026:

* Roxie's 14 non-head body parts have the same vertex count and vertex order as
  the Rthro Slender mannequin, so her Roblox-authored weights are copied onto the
  Slender mannequin by vertex index (the head is matched by closest surface).
* Roblox publishes no rigged Rthro Normal mannequin. For Rthro Normal the Roxie
  rig is fitted part by part (each part's bounding box) and the weights are
  transferred by closest surface. The rig is tagged ``transferred`` so the UI
  can say so.

Extra bones (Spine, Chest, clavicles, fingers, toes, face) are folded into the
17 R15 bones, at most 4 influences per vertex (see ``rig.clean_weights``).
"""

from __future__ import annotations

import os
import urllib.request
import zipfile

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc

from . import mannequin, paths
from .constants import (
    BODY_GEO_SUFFIX,
    BODY_PARTS,
    MANNEQUINS,
    R15_BONES,
    R15_PARENTS,
    RIG_OBJECT_PREFIX,
    RIG_SOURCE,
    ROLE_PROP,
    ROLE_REFERENCE,
)
from .rig import Bounds, blend_weights, bone_part, clean_weights, fit_point, same_mesh

RIG_FIT_PROP = "atelier_rig_fit"


class RigError(Exception):
    pass


# -- source download -------------------------------------------------------------------
def ensure_rig_source() -> str:
    """Download Roblox's Roxie zip once and return the path of the extracted FBX."""
    folder = paths.cache_dir("rig")
    fbx = os.path.join(folder, os.path.basename(RIG_SOURCE["member"]))
    if os.path.exists(fbx) and os.path.getsize(fbx) > 0:
        return fbx
    zpath = os.path.join(folder, RIG_SOURCE["filename"])
    if not (os.path.exists(zpath) and os.path.getsize(zpath) > 0):
        tmp = zpath + ".part"
        try:
            req = urllib.request.Request(RIG_SOURCE["url"], headers={"User-Agent": "Atelier-Blender"})
            with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as f:  # noqa: S310
                f.write(resp.read())
            os.replace(tmp, zpath)
        except OSError as e:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise RigError(f"Couldn't download {RIG_SOURCE['label']}: {e}") from e
    try:
        with zipfile.ZipFile(zpath) as z, z.open(RIG_SOURCE["member"]) as src, open(fbx + ".part", "wb") as dst:
            dst.write(src.read())
        os.replace(fbx + ".part", fbx)
    except (KeyError, zipfile.BadZipFile, OSError) as e:
        raise RigError(f"{RIG_SOURCE['filename']} doesn't contain {RIG_SOURCE['member']}: {e}") from e
    return fbx


# -- small helpers ---------------------------------------------------------------------
def rig_object_name(body_type: str) -> str:
    return f"{RIG_OBJECT_PREFIX}: {MANNEQUINS[body_type]['label']}"


def find_rig(ref_coll) -> bpy.types.Object | None:
    if ref_coll is None:
        return None
    for o in ref_coll.objects:
        if o.type == "ARMATURE":
            return o
    return None


def rig_for_body(body_type: str) -> bpy.types.Object | None:
    return find_rig(bpy.data.collections.get(mannequin.reference_collection_name(body_type)))


def _parts(objs) -> dict[str, bpy.types.Object]:
    out = {}
    for o in objs:
        name = mannequin.base_name(o.name)
        if o.type == "MESH" and name.endswith(BODY_GEO_SUFFIX) and name[: -len(BODY_GEO_SUFFIX)] in BODY_PARTS:
            out[name[: -len(BODY_GEO_SUFFIX)]] = o
    return out


def _world_coords(obj) -> list[Vector]:
    mw = obj.matrix_world
    return [mw @ v.co for v in obj.data.vertices]


def _bounds(points) -> Bounds:
    lo = tuple(min(p[i] for p in points) for i in range(3))
    hi = tuple(max(p[i] for p in points) for i in range(3))
    return lo, hi  # type: ignore[return-value]


def _vertex_weights(obj) -> list[dict[str, float]]:
    names = {g.index: g.name for g in obj.vertex_groups}
    return [{names[g.group]: g.weight for g in v.groups if g.group in names and g.weight > 0.0} for v in obj.data.vertices]


def _triangles(obj) -> list[tuple[int, int, int]]:
    me = obj.data
    me.calc_loop_triangles()
    return [tuple(t.vertices) for t in me.loop_triangles]


class SurfaceWeights:
    """Closest-surface lookup of interpolated skin weights over one or more meshes."""

    def __init__(self):
        self._verts: list[Vector] = []
        self._weights: list[dict[str, float]] = []
        self._tris: list[tuple[int, int, int]] = []
        self._tree = None

    def add(self, coords, weights, tris) -> None:
        base = len(self._verts)
        self._verts.extend(coords)
        self._weights.extend(weights)
        self._tris.extend((a + base, b + base, c + base) for a, b, c in tris)
        self._tree = None

    def lookup(self, p: Vector) -> dict[str, float]:
        if self._tree is None:
            if not self._tris:
                return {}
            self._tree = BVHTree.FromPolygons(self._verts, self._tris, all_triangles=True)
        loc, _n, idx, _d = self._tree.find_nearest(p)
        if idx is None:
            return {}
        tri = self._tris[idx]
        factors = poly_3d_calc([self._verts[i] for i in tri], loc)
        return blend_weights((self._weights[i], f) for i, f in zip(tri, factors, strict=True))


def _write_weights(obj, weights: list[dict[str, float]]) -> None:
    for g in list(obj.vertex_groups):
        if g.name in R15_BONES:
            obj.vertex_groups.remove(g)
    groups = {}
    for i, w in enumerate(weights):
        for bone, value in w.items():
            g = groups.get(bone)
            if g is None:
                g = groups[bone] = obj.vertex_groups.get(bone) or obj.vertex_groups.new(name=bone)
            g.add([i], value, "REPLACE")


def bind_to_rig(obj, rig) -> None:
    """Parent to the rig (keeping the world transform) and add/refresh the Armature modifier."""
    mw = obj.matrix_world.copy()
    obj.parent = rig
    obj.matrix_parent_inverse = rig.matrix_world.inverted()
    obj.matrix_world = mw
    mod = next((m for m in obj.modifiers if m.type == "ARMATURE"), None)
    if mod is None:
        mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    mod.use_vertex_groups = True
    mod.use_bone_envelopes = False


def _create_armature(context, name: str, bones: dict[str, tuple[Vector, Vector]], collection) -> bpy.types.Object:
    data = bpy.data.armatures.new(name)
    rig = bpy.data.objects.new(name, data)
    collection.objects.link(rig)
    view_layer = context.view_layer
    prev_active = view_layer.objects.active
    prev_mode = context.object.mode if context.object else "OBJECT"
    if prev_mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    view_layer.objects.active = rig
    with context.temp_override(active_object=rig, object=rig, selected_objects=[rig], selected_editable_objects=[rig]):
        bpy.ops.object.mode_set(mode="EDIT")
        try:
            ebs = {}
            for bone in R15_BONES:
                head, tail = bones[bone]
                if (tail - head).length < 1e-4:
                    tail = head + Vector((0.0, 0.0, 0.1))
                eb = data.edit_bones.new(bone)
                eb.head, eb.tail, eb.roll = head, tail, 0.0
                ebs[bone] = eb
            for bone, parent in R15_PARENTS.items():
                if parent:
                    ebs[bone].parent = ebs[parent]
                    ebs[bone].use_connect = False
        finally:
            bpy.ops.object.mode_set(mode="OBJECT")
    view_layer.objects.active = prev_active
    data.display_type = "STICK"
    rig.show_in_front = True
    return rig


# -- building the reference rig ---------------------------------------------------------
def build_rig(context, body_type: str, ref_coll) -> bpy.types.Object:
    """Give the reference body in ``ref_coll`` an R15 armature and skin weights."""
    existing = find_rig(ref_coll)
    if existing is not None:
        return existing
    dst_parts = _parts(ref_coll.objects)
    if set(dst_parts) != set(BODY_PARTS):
        raise RigError("The reference body is missing parts; re-add the mannequin.")
    fit_mode = MANNEQUINS[body_type].get("rig_fit", "transferred")

    imp = mannequin.ScratchImport(context, ensure_rig_source())
    try:
        src_rig = next((o for o in imp.new_objs if o.type == "ARMATURE"), None)
        src_parts = _parts(imp.new_objs)
        if src_rig is None or set(src_parts) != set(BODY_PARTS):
            raise RigError(f"{RIG_SOURCE['label']} has an unexpected layout.")
        src_rig.data.pose_position = "REST"

        src_coords = {p: _world_coords(o) for p, o in src_parts.items()}
        dst_coords = {p: _world_coords(o) for p, o in dst_parts.items()}
        src_bounds = {p: _bounds(c) for p, c in src_coords.items()}
        dst_bounds = {p: _bounds(c) for p, c in dst_coords.items()}

        # Bones: R15 heads/tails mapped from the source part box to the target part box.
        rmw = src_rig.matrix_world
        bones = {}
        for bone in R15_BONES:
            b = src_rig.data.bones.get(bone)
            if b is None:
                raise RigError(f"{RIG_SOURCE['label']} has no {bone} bone.")
            part = bone_part(bone)
            head = fit_point(tuple(rmw @ b.head_local), src_bounds[part], dst_bounds[part])
            tail = fit_point(tuple(rmw @ b.tail_local), src_bounds[part], dst_bounds[part])
            bones[bone] = (Vector(head), Vector(tail))

        # Weights, per part.
        src_counts = {p: len(c) for p, c in src_coords.items()}
        dst_counts = {p: len(c) for p, c in dst_coords.items()}
        part_weights = {}
        for part in dst_parts:
            src_w = _vertex_weights(src_parts[part])
            if fit_mode == "same_mesh" and same_mesh(src_counts, dst_counts, part):
                part_weights[part] = [clean_weights(w) for w in src_w]
                continue
            surf = SurfaceWeights()
            fitted = [Vector(fit_point(tuple(c), src_bounds[part], dst_bounds[part])) for c in src_coords[part]]
            surf.add(fitted, src_w, _triangles(src_parts[part]))
            part_weights[part] = [surf.lookup(c) or {part: 1.0} for c in dst_coords[part]]
    finally:
        imp.finish([])

    rig = _create_armature(context, rig_object_name(body_type), bones, ref_coll)
    rig[ROLE_PROP] = ROLE_REFERENCE
    rig[RIG_FIT_PROP] = fit_mode
    rig.hide_select = True
    for part, obj in dst_parts.items():
        _write_weights(obj, part_weights[part])
        bind_to_rig(obj, rig)
    rig.matrix_world = Matrix.Identity(4)
    return rig


# -- skinning an item --------------------------------------------------------------------
def body_surface(ref_coll) -> SurfaceWeights:
    surf = SurfaceWeights()
    for obj in _parts(ref_coll.objects).values():
        surf.add(_world_coords(obj), _vertex_weights(obj), _triangles(obj))
    return surf


def skin_to_body(obj, body_type: str) -> bpy.types.Object:
    """Copy the reference body's weights onto ``obj`` (closest surface) and bind it to the rig."""
    ref_coll = bpy.data.collections.get(mannequin.reference_collection_name(body_type))
    rig = find_rig(ref_coll)
    if rig is None:
        reason = ref_coll.get("atelier_rig_error") if ref_coll else None
        raise RigError("The reference body has no rig" + (f" ({reason})." if reason else "; use Rig Mannequin."))
    surf = body_surface(ref_coll)
    coords = _world_coords(obj)
    _write_weights(obj, [surf.lookup(c) for c in coords])
    bind_to_rig(obj, rig)
    return rig
