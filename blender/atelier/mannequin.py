"""Download Roblox's Rthro mannequins and strip them down to what accessory work needs.

Each ``*_With-Cages.fbx`` contains (checked against the files published in 2026):
  * ``Body_Parts`` -> 15 ``<Part>_Geo`` meshes            KEEP as a locked reference body
  * ``Cages for body creation`` -> 15 ``<Part>_OuterCage``  REMOVE (only for making bodies)
  * ``Cages for clothing creation`` -> ``ClothingName_InnerCage`` / ``_OuterCage``
                                                            KEEP for layered clothing
  * per-object ``|Scene`` actions, ``lambert*`` materials   REMOVE
The two files use different parent transforms (100x/0.01x scale, 90 degree
rotations), so kept meshes get their world transform baked into the mesh data.
"""

from __future__ import annotations

import os
import urllib.request

import bpy
from mathutils import Matrix

from . import paths
from .constants import (
    BODY_GEO_SUFFIX,
    BODY_PARTS,
    INNER_CAGE_SUFFIX,
    MANNEQUIN_CLOTHING_CAGE_PREFIX,
    MANNEQUINS,
    OUTER_CAGE_SUFFIX,
    REFERENCE_COLLECTION_PREFIX,
    ROLE_INNER_CAGE,
    ROLE_OUTER_CAGE,
    ROLE_PROP,
    ROLE_REFERENCE,
)


class MannequinError(Exception):
    pass


def base_name(obj_name: str) -> str:
    """Strip Blender's ``.001`` duplicate suffix."""
    head, dot, tail = obj_name.rpartition(".")
    return head if dot and tail.isdigit() else obj_name


def ensure_downloaded(body_type: str) -> str:
    info = MANNEQUINS[body_type]
    path = os.path.join(paths.cache_dir("mannequins"), info["filename"])
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    tmp = path + ".part"
    try:
        req = urllib.request.Request(info["url"], headers={"User-Agent": "Atelier-Blender"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as f:  # noqa: S310
            f.write(resp.read())
        os.replace(tmp, path)
    except OSError as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise MannequinError(f"Couldn't download the {info['label']} mannequin: {e}") from e
    return path


def reference_collection_name(body_type: str) -> str:
    return f"{REFERENCE_COLLECTION_PREFIX}: {MANNEQUINS[body_type]['label']}"


def _bake_world(obj: bpy.types.Object) -> None:
    mw = obj.matrix_world.copy()
    obj.parent = None
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    obj.data.transform(mw)
    obj.matrix_world = Matrix.Identity(4)
    obj.animation_data_clear()


def _link_only(obj: bpy.types.Object, collection: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    collection.objects.link(obj)


def _ensure_child_collection(parent: bpy.types.Collection, name: str) -> bpy.types.Collection:
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
    if coll.name not in parent.children:
        parent.children.link(coll)
    return coll


def root_collection(scene: bpy.types.Scene) -> bpy.types.Collection:
    return _ensure_child_collection(scene.collection, "Atelier")


def import_mannequin(context, body_type: str, want_reference: bool = True, cage_target: bpy.types.Collection | None = None):
    """Import a mannequin and keep only the reference body and/or clothing cages.

    Cages are kept only when ``cage_target`` is given; they are moved into it.
    Returns ``(reference_collection or None, {"inner": obj, "outer": obj} or {})``.
    """
    want_cages = cage_target is not None
    path = ensure_downloaded(body_type)
    scene = context.scene
    before_objs = set(bpy.data.objects)
    before_actions = set(bpy.data.actions)
    before_mats = set(bpy.data.materials)

    # Import into a scratch collection so nothing lands in the user's active collection.
    scratch = bpy.data.collections.new("_atelier_import")
    scene.collection.children.link(scratch)
    layer_coll = context.view_layer.layer_collection.children[scratch.name]
    prev_active = context.view_layer.active_layer_collection
    context.view_layer.active_layer_collection = layer_coll
    try:
        result = bpy.ops.import_scene.fbx(filepath=path)
    finally:
        context.view_layer.active_layer_collection = prev_active
    if "FINISHED" not in result:
        bpy.data.collections.remove(scratch)
        raise MannequinError("FBX import of the mannequin failed.")

    new_objs = [o for o in bpy.data.objects if o not in before_objs]
    ref_coll = None
    existing_ref = bpy.data.collections.get(reference_collection_name(body_type))
    if want_reference and existing_ref is None:
        ref_coll = _ensure_child_collection(root_collection(scene), reference_collection_name(body_type))
    elif want_reference:
        ref_coll = existing_ref

    cages: dict[str, bpy.types.Object] = {}
    keep: list[bpy.types.Object] = []
    for obj in new_objs:
        name = base_name(obj.name)
        is_geo = obj.type == "MESH" and name.endswith(BODY_GEO_SUFFIX) and name[: -len(BODY_GEO_SUFFIX)] in BODY_PARTS
        is_cloth_cage = obj.type == "MESH" and name.startswith(MANNEQUIN_CLOTHING_CAGE_PREFIX)
        if is_geo and want_reference and existing_ref is None:
            keep.append(obj)
        elif is_cloth_cage and want_cages and name.endswith(INNER_CAGE_SUFFIX):
            cages["inner"] = obj
            keep.append(obj)
        elif is_cloth_cage and want_cages and name.endswith(OUTER_CAGE_SUFFIX):
            cages["outer"] = obj
            keep.append(obj)

    # Bake transforms while parents still exist.
    for obj in keep:
        _bake_world(obj)
    for obj in new_objs:
        if obj not in keep:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0 and isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)

    for obj in keep:
        if obj in cages.values():
            obj[ROLE_PROP] = ROLE_INNER_CAGE if obj is cages.get("inner") else ROLE_OUTER_CAGE
            obj.data.materials.clear()
            obj.display_type = "WIRE"
            obj.show_in_front = True
            _link_only(obj, cage_target)
        else:
            obj[ROLE_PROP] = ROLE_REFERENCE
            obj.name = base_name(obj.name)
            obj.hide_select = True
            _link_only(obj, ref_coll)

    # The importer creates one "<object>|Scene" action per object; none are wanted.
    for a in set(bpy.data.actions) - before_actions:
        bpy.data.actions.remove(a, do_unlink=True)
    for m in set(bpy.data.materials) - before_mats:
        if m.users == 0:
            bpy.data.materials.remove(m)

    if ref_coll is not None:
        ref_coll[ROLE_PROP] = ROLE_REFERENCE
        ref_coll["atelier_body_type"] = body_type
    bpy.data.collections.remove(scratch)
    return ref_coll, cages


def part_bounds(ref_coll: bpy.types.Collection) -> dict:
    """World-space bounds per R15 part from a reference collection."""
    out = {}
    for obj in ref_coll.objects:
        name = base_name(obj.name)
        if obj.type != "MESH" or not name.endswith(BODY_GEO_SUFFIX):
            continue
        mw = obj.matrix_world
        pts = [mw @ v.co for v in obj.data.vertices]
        if not pts:
            continue
        lo = tuple(min(p[i] for p in pts) for i in range(3))
        hi = tuple(max(p[i] for p in pts) for i in range(3))
        out[name[: -len(BODY_GEO_SUFFIX)]] = (lo, hi)
    return out
