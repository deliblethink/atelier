"""Item = one accessory, stored as a Collection tagged with ``collection.atelier``."""

from __future__ import annotations

import os
import re

import bmesh
import bpy

from . import mannequin, paths
from .checks import ItemSnapshot, MeshInfo
from .constants import (
    INNER_CAGE_SUFFIX,
    OUTER_CAGE_SUFFIX,
    ROLE_ATTACHMENT,
    ROLE_INNER_CAGE,
    ROLE_OUTER_CAGE,
    ROLE_PROP,
    ROLE_RENDER,
)
from .geometry import attachment_marker_name, attachment_position, blender_to_roblox_vector, export_marker_name
from .handoff import Job

_NAME_RE = re.compile(r"[^A-Za-z0-9_]")


def sanitize_name(name: str) -> str:
    name = _NAME_RE.sub("_", name.strip()) or "Accessory"
    return name if not name[0].isdigit() else "_" + name


# -- roles ---------------------------------------------------------------------------
def role(obj) -> str | None:
    return obj.get(ROLE_PROP)


def objects_with_role(coll, r: str) -> list:
    return [o for o in coll.objects if role(o) == r]


def render_meshes(coll) -> list:
    """Meshes in the item that aren't cages or markers (tagged or not)."""
    return [o for o in coll.objects if o.type == "MESH" and role(o) in (None, ROLE_RENDER)]


def cage(coll, which: str):
    found = objects_with_role(coll, ROLE_INNER_CAGE if which == "inner" else ROLE_OUTER_CAGE)
    return found[0] if found else None


def marker(coll):
    found = objects_with_role(coll, ROLE_ATTACHMENT)
    return found[0] if found else None


# -- creation ------------------------------------------------------------------------
def create_item(context, name: str, kind: str, body_type: str, accessory_type: str):
    """Create the item collection, the reference mannequin, cages and an attachment marker."""
    name = sanitize_name(name)
    root = mannequin.root_collection(context.scene)
    coll = bpy.data.collections.new(name)
    root.children.link(coll)
    s = coll.atelier
    s.is_item = True
    s.body_type = body_type
    s.kind = kind
    if kind == "LAYERED":
        s.layered_type = accessory_type
    else:
        s.rigid_type = accessory_type  # update callbacks set the default attachment

    ref_coll, cages = mannequin.import_mannequin(
        context, body_type, want_reference=True, cage_target=coll if kind == "LAYERED" else None
    )
    if cages:
        _name_cages(coll, cages)

    place_marker(coll, ref_coll)
    context.scene.atelier.active_item = coll
    return coll


def _name_cages(coll, cages) -> None:
    cages["inner"].name = coll.name + INNER_CAGE_SUFFIX
    cages["outer"].name = coll.name + OUTER_CAGE_SUFFIX
    cages["inner"].hide_viewport = True  # the inner cage should match the body; usually left alone


def add_cages(context, coll) -> None:
    """Add Roblox's template clothing cages to an item that has none (or is missing one)."""
    for which in ("inner", "outer"):
        old = cage(coll, which)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
    _, cages = mannequin.import_mannequin(context, coll.atelier.body_type, want_reference=False, cage_target=coll)
    if len(cages) != 2:
        raise mannequin.MannequinError("The mannequin file had no clothing cages.")
    _name_cages(coll, cages)


def _marker_mesh(name: str):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=0.05)
    bm.to_mesh(me)
    bm.free()
    return me


def place_marker(coll, ref_coll=None):
    """Create or move the ``<Attachment>_Att`` marker to its estimated body position."""
    s = coll.atelier
    if ref_coll is None:
        ref_coll = bpy.data.collections.get(mannequin.reference_collection_name(s.body_type))
    mname = attachment_marker_name(s.attachment)
    obj = marker(coll)
    if obj is None:
        obj = bpy.data.objects.new(mname, _marker_mesh(mname))
        obj[ROLE_PROP] = ROLE_ATTACHMENT
        obj.display_type = "WIRE"
        obj.show_in_front = True
        obj.show_name = True
        coll.objects.link(obj)
    obj.name = mname
    obj.data.name = mname
    if ref_coll is not None:
        bounds = mannequin.part_bounds(ref_coll)
        if bounds:
            obj.location = attachment_position(s.attachment, bounds)
    return obj


def assign_render_mesh(coll, obj) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)
    obj[ROLE_PROP] = ROLE_RENDER
    obj.name = coll.name


# -- snapshot for checks ---------------------------------------------------------------
def _mesh_info(obj, depsgraph) -> MeshInfo:
    ev = obj.evaluated_get(depsgraph)
    me = ev.to_mesh()
    try:
        me.calc_loop_triangles()
        uv_sig = None
        if me.uv_layers:
            data = me.uv_layers[0].data
            uv_sig = hash(tuple((round(d.uv[0], 4), round(d.uv[1], 4)) for d in data))
        info = MeshInfo(
            name=obj.name,
            verts=len(me.vertices),
            faces=len(me.polygons),
            tris=len(me.loop_triangles),
            uv_layers=len(me.uv_layers),
            uv_signature=uv_sig,
        )
    finally:
        ev.to_mesh_clear()
    rot_ok = all(abs(a) < 1e-4 for a in obj.rotation_euler) and obj.rotation_mode != "QUATERNION"
    scale_ok = all(abs(v - 1.0) < 1e-4 for v in obj.scale)
    info.transforms_applied = rot_ok and scale_ok
    return info


def snapshot(context, coll) -> ItemSnapshot:
    dg = context.evaluated_depsgraph_get()
    s = coll.atelier
    inner, outer = cage(coll, "inner"), cage(coll, "outer")
    return ItemSnapshot(
        name=coll.name,
        kind=s.kind_key,
        render_meshes=[_mesh_info(o, dg) for o in render_meshes(coll)],
        inner_cage=_mesh_info(inner, dg) if inner else None,
        outer_cage=_mesh_info(outer, dg) if outer else None,
        has_attachment_marker=marker(coll) is not None,
    )


# -- export --------------------------------------------------------------------------
def export_dir(prefs) -> str:
    d = bpy.path.abspath(prefs.export_dir) if prefs.export_dir else paths.cache_dir("exports")
    os.makedirs(d, exist_ok=True)
    return d


def export_item(context, coll, prefs) -> str:
    """Export the item to ``<export dir>/<name>.fbx`` and return the path."""
    s = coll.atelier
    renders = render_meshes(coll)
    if len(renders) != 1:
        raise RuntimeError("The item needs exactly one render mesh.")
    render = renders[0]
    render.name = coll.name
    render[ROLE_PROP] = ROLE_RENDER
    objs = [render]
    if s.kind == "LAYERED":
        for which, suffix in (("inner", INNER_CAGE_SUFFIX), ("outer", OUTER_CAGE_SUFFIX)):
            c = cage(coll, which)
            if c is None:
                raise RuntimeError(f"Missing {which} cage.")
            c.name = coll.name + suffix
            objs.append(c)
    mk = marker(coll)
    if mk is not None:
        objs.append(mk)
    for o in list(objs):
        for mod in o.modifiers:
            if mod.type == "ARMATURE" and mod.object and mod.object not in objs:
                objs.append(mod.object)

    path = os.path.join(export_dir(prefs), coll.name + ".fbx")
    view_layer = context.view_layer
    prev_sel = [o for o in view_layer.objects if o.select_get()]
    prev_active = view_layer.objects.active
    restore = []
    mk_parent = None
    try:
        for o in view_layer.objects:
            o.select_set(False)
        for o in objs:
            restore.append((o, o.hide_get(), o.hide_select, o.hide_viewport))
            o.hide_viewport = False
            o.hide_set(False)
            o.hide_select = False
            o.select_set(True)
        if mk is not None:
            # Parent the marker under the render mesh so the importer nests it there, and
            # give it a name Studio imports as a plain MeshPart for every accessory kind.
            mk_parent = (mk.parent, mk.matrix_world.copy(), mk.name)
            mk.name = export_marker_name(s.attachment)
            mk.parent = render
            mk.matrix_parent_inverse = render.matrix_world.inverted()
        view_layer.objects.active = render
        bpy.ops.export_scene.fbx(
            filepath=path,
            use_selection=True,
            object_types={"MESH", "ARMATURE", "EMPTY"},
            # Roblox's recommended setting: "Apply Scalings: FBX Unit Scale" imports into
            # Studio (and back into Blender) at the same scale.
            global_scale=prefs.export_scale,
            apply_unit_scale=True,
            apply_scale_options="FBX_SCALE_UNITS",
            axis_forward="-Z",
            axis_up="Y",
            use_mesh_modifiers=True,
            mesh_smooth_type="FACE",
            add_leaf_bones=False,
            bake_anim=False,
            path_mode="COPY",
            embed_textures=True,
            use_custom_props=False,
        )
    finally:
        if mk is not None and mk_parent is not None:
            mk.parent = mk_parent[0]
            mk.matrix_world = mk_parent[1]
            mk.name = mk_parent[2]
        for o, hidden, hide_sel, hide_vp in restore:
            o.hide_viewport = hide_vp
            o.hide_set(hidden)
            o.hide_select = hide_sel
        for o in view_layer.objects:
            o.select_set(o in prev_sel)
        view_layer.objects.active = prev_active
    s.last_export = path
    return path


def build_job(coll, fbx_path: str | None) -> Job:
    s = coll.atelier
    renders = render_meshes(coll)
    mk = marker(coll)
    offset = None
    if mk is not None and renders:
        d = mk.matrix_world.translation - renders[0].matrix_world.translation
        offset = [round(v, 4) for v in blender_to_roblox_vector((d.x, d.y, d.z))]
    from .constants import AVATAR_PART_SCALE_TYPE, MANNEQUINS

    return Job(
        name=coll.name,
        kind=s.kind_key,
        accessory_type=s.accessory_type,
        attachment=s.attachment,
        body_type=MANNEQUINS[s.body_type]["studio_body_type"],
        asset_id=int(s.asset_id) if s.asset_id.isdigit() else None,
        fbx_path=fbx_path,
        render_mesh=coll.name,
        inner_cage=coll.name + INNER_CAGE_SUFFIX if s.kind == "LAYERED" else None,
        outer_cage=coll.name + OUTER_CAGE_SUFFIX if s.kind == "LAYERED" else None,
        attachment_offset=offset,
        part_scale_type=AVATAR_PART_SCALE_TYPE.get(s.body_type) if s.kind == "RIGID" else None,
    )
