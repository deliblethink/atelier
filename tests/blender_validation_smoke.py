"""Marketplace validation checks inside real Blender (needs the cached or downloadable mannequin).

    blender --background --factory-startup --python tests/blender_validation_smoke.py -- <scratch dir>

Copy blender/atelier to <scratch dir>/addon/atelier first. Results go to <scratch dir>/validation.json.
"""

import json
import os
import sys
import time
import traceback

import bpy

root = sys.argv[sys.argv.index("--") + 1]
sys.path.insert(0, os.path.join(root, "addon"))
out = {}


def summary(issues):
    return [f"{i.level} [{i.code or 'Export'}] {i.message} ({i.domain}:{len(i.indices)})" for i in issues]


try:
    import addon_utils

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("atelier", default_set=True)
    from atelier import item, validate

    prefs = bpy.context.preferences.addons["atelier"].preferences
    ctx = bpy.context

    # 1. Fresh layered item; the "clothing" is the outer cage pushed out 2%, so it sits outside the cage.
    bpy.ops.atelier.new_item("EXEC_DEFAULT", name="Jacket", kind="LAYERED", layered_type="Jacket", body_type="RTHRO")
    coll = bpy.data.collections["Jacket"]
    outer = item.cage(coll, "outer")
    me = outer.data.copy()
    for v in me.vertices:
        v.co *= 1.02
    jacket = bpy.data.objects.new("jacket", me)
    ctx.scene.collection.objects.link(jacket)
    ctx.view_layer.objects.active = jacket
    jacket.select_set(True)
    bpy.ops.atelier.assign_mesh()
    t = time.time()
    out["layered_untouched_cage"] = summary(validate.run(ctx, coll, prefs))
    out["layered_seconds"] = round(time.time() - t, 2)

    # 2. Push the outer cage's torso out past the jacket: mesh now inside, cage moved.
    zs = [v.co.z for v in outer.data.vertices]
    zmid = (min(zs) + max(zs)) / 2
    for v in outer.data.vertices:
        if v.co.z > zmid:
            v.co *= 1.05
    out["layered_cage_moved"] = summary(validate.run(ctx, coll, prefs))

    # 3. "Show" selects the faulty elements.
    issues = validate.results(coll)
    idx = next((n for n, i in enumerate(issues) if i.indices), None)
    if idx is not None:
        r = bpy.ops.atelier.show_issue(index=idx)
        obj = ctx.view_layer.objects.active
        bpy.ops.object.mode_set(mode="OBJECT")
        sel = (
            sum(1 for v in obj.data.vertices if v.select)
            if issues[idx].domain == "VERT"
            else sum(1 for p in obj.data.polygons if p.select)
        )
        out["show"] = [str(r), issues[idx].code, obj.name, len(issues[idx].indices), sel]

    # 4. Rigid hat: a clean cylinder passes; a huge one fails the bounding box; skinning is rejected.
    bpy.ops.atelier.new_item("EXEC_DEFAULT", name="Crown", kind="RIGID", rigid_type="Hat", body_type="RTHRO")
    crown = bpy.data.collections["Crown"]
    loc = item.marker(crown).location.copy()
    bpy.ops.mesh.primitive_cylinder_add(radius=0.4, depth=0.3, location=loc)
    bpy.ops.atelier.assign_mesh()
    out["rigid_clean"] = summary(validate.run(ctx, crown, prefs))
    cyl = item.render_meshes(crown)[0]
    cyl.scale = (4, 4, 4)
    bpy.ops.object.transform_apply(scale=True)
    bpy.ops.object.armature_add(location=loc)
    arm = ctx.active_object
    mod = cyl.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    vg = cyl.vertex_groups.new(name=arm.data.bones[0].name)
    vg.add(list(range(len(cyl.data.vertices))), 1.0, "REPLACE")
    # a degenerate face and a duplicate vertex
    cyl.data.vertices[0].co = cyl.data.vertices[1].co
    ctx.view_layer.objects.active = cyl
    out["rigid_bad"] = summary(validate.run(ctx, crown, prefs))
except Exception:
    out["error"] = traceback.format_exc()
json.dump(out, open(os.path.join(root, "validation.json"), "w"), indent=1, default=str)
