"""Smoke test inside real Blender (needs network for the mannequin download).

    blender --background --factory-startup --python tests/blender_smoke.py -- <scratch dir>

Copy blender/atelier to <scratch dir>/addon/atelier first. Results go to <scratch dir>/devtest.json.
"""

import json
import os
import sys
import traceback
import urllib.request

import bpy

root = sys.argv[sys.argv.index("--") + 1]
sys.path.insert(0, os.path.join(root, "addon"))
out = {"log": []}


def log(*a):
    out["log"].append(" ".join(str(x) for x in a))


try:
    import addon_utils

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("atelier", default_set=True)
    from atelier import item, mannequin, runtime

    prefs = bpy.context.preferences.addons["atelier"].preferences
    prefs.export_dir = os.path.join(root, "exports")
    prefs.bridge_port = 34999
    ctx = bpy.context
    r = bpy.ops.atelier.new_item("EXEC_DEFAULT", name="Hoodie", kind="LAYERED", layered_type="Jacket", body_type="RTHRO")
    log("new_item", r)
    coll = bpy.data.collections["Hoodie"]
    out["collections"] = {
        c.name: [o.name for o in c.objects] + ["/" + ch.name for ch in c.children] for c in bpy.data.collections
    }
    ref = bpy.data.collections["Atelier Reference: Rthro"]
    b = mannequin.part_bounds(ref)
    out["body_extent"] = [
        [round(min(v[0][i] for v in b.values()), 3) for i in range(3)],
        [round(max(v[1][i] for v in b.values()), 3) for i in range(3)],
    ]
    out["head"] = [list(map(lambda x: round(x, 3), v)) for v in b["Head"]]

    def rig_summary(ref_coll):
        from atelier import rigging

        rig = rigging.find_rig(ref_coll)
        if rig is None:
            return {"error": ref_coll.get("atelier_rig_error")}
        res = {
            "fit": rig.get(rigging.RIG_FIT_PROP),
            "bones": {
                bn.name: [[round(x, 3) for x in bn.head_local], bn.parent.name if bn.parent else None] for bn in rig.data.bones
            },
            "parts": {},
        }
        for o in ref_coll.objects:
            if o.type != "MESH":
                continue
            names = {g.index: g.name for g in o.vertex_groups}
            infl = [len([g for g in v.groups if g.weight > 0]) for v in o.data.vertices]
            sums = [sum(g.weight for g in v.groups) for v in o.data.vertices]
            dominant = {}
            for v in o.data.vertices:
                if v.groups:
                    top = max(v.groups, key=lambda g: g.weight)
                    dominant[names[top.group]] = dominant.get(names[top.group], 0) + 1
            res["parts"][o.name.split(".")[0]] = {
                "groups": sorted(names.values()),
                "max_infl": max(infl or [0]),
                "unweighted": infl.count(0),
                "sum_range": [round(min(sums or [0]), 3), round(max(sums or [0]), 3)],
                "dominant": dominant,
                "parent": o.parent.name if o.parent else None,
                "mods": [m.type for m in o.modifiers],
            }
        return res

    out["rig_rthro"] = rig_summary(ref)
    out["leftfoot_center_x"] = round((b["LeftFoot"][0][0] + b["LeftFoot"][1][0]) / 2, 3)
    mk = item.marker(coll)
    out["marker"] = [mk.name, [round(x, 3) for x in mk.location]]
    inner = item.cage(coll, "inner")
    outer = item.cage(coll, "outer")

    def bbox(o):
        pts = [o.matrix_world @ v.co for v in o.data.vertices]
        return [[round(min(p[i] for p in pts), 3) for i in range(3)], [round(max(p[i] for p in pts), 3) for i in range(3)]]

    out["outer_cage_bbox"] = bbox(outer)
    out["orphans"] = {
        "meshes": len([m for m in bpy.data.meshes if m.users == 0]),
        "materials": [m.name for m in bpy.data.materials],
        "actions": len(bpy.data.actions),
        "objects": len(bpy.data.objects),
    }
    # fake clothing: a copy of the outer cage pushed out a bit, with UVs
    me = outer.data.copy()
    me.name = "jacket_mesh"
    for v in me.vertices:
        v.co *= 1.02
    jacket = bpy.data.objects.new("jacket", me)
    bpy.context.scene.collection.objects.link(jacket)
    ctx.view_layer.objects.active = jacket
    jacket.select_set(True)
    log("assign", bpy.ops.atelier.assign_mesh())
    try:
        log("check", bpy.ops.atelier.check())
    except RuntimeError as e:  # the fake jacket is not Marketplace-valid; keep going
        log("check reported", str(e).strip())
    out["status_after_check"] = coll.atelier.status
    out["jacket_skin"] = {
        "parent": jacket.parent.name if jacket.parent else None,
        "mods": [m.type for m in jacket.modifiers],
        "groups": sorted(g.name for g in jacket.vertex_groups),
        "max_infl": max(len(v.groups) for v in jacket.data.vertices),
        "unweighted": sum(1 for v in jacket.data.vertices if not v.groups),
    }
    from atelier.checks import check_item

    out["issues"] = [str(i) for i in check_item(item.snapshot(ctx, coll))]
    log("export", item.export_item(ctx, coll, prefs))
    path = coll.atelier.last_export
    out["export"] = [path, os.path.getsize(path)]
    # inspect the FBX we wrote vs Roblox's file
    from io_scene_fbx import parse_fbx

    def fbx_summary(p):
        elem, ver = parse_fbx.parse(p)
        gs = {}
        objs = []
        for e in elem.elems:
            if e.id == b"GlobalSettings":
                for p70 in e.elems:
                    for prop in p70.elems:
                        k = prop.props[0].decode() if isinstance(prop.props[0], bytes) else prop.props[0]
                        if k in (
                            "UnitScaleFactor",
                            "OriginalUnitScaleFactor",
                            "UpAxis",
                            "UpAxisSign",
                            "FrontAxis",
                            "FrontAxisSign",
                            "CoordAxis",
                            "CoordAxisSign",
                        ):
                            gs[k] = prop.props[-1]
            if e.id == b"Objects":
                for o in e.elems:
                    if o.id == b"Model":
                        objs.append(o.props[1].split(b"\x00")[0].decode(errors="replace"))
                    if o.id == b"Geometry" and len(objs) < 50:
                        for g in o.elems:
                            if g.id == b"Vertices":
                                vs = g.props[0]
                                objs.append(
                                    (
                                        "geom",
                                        o.props[1].split(b"\x00")[0].decode(errors="replace"),
                                        round(max(abs(x) for x in vs), 3),
                                    )
                                )
        return {"ver": ver, "global": gs, "models": objs[:60]}

    out["our_fbx"] = fbx_summary(path)
    rb = os.path.join(mannequin.paths.cache_dir("mannequins"), "RthroMannequin_With-Cages.fbx")
    out["roblox_fbx"] = fbx_summary(rb)
    # round trip: re-import our FBX and compare world size
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    out["roundtrip"] = {
        o.name: [
            [round(x, 3) for x in o.dimensions],
            [round(x, 3) for x in o.matrix_world.to_scale()],
            o.parent.name if o.parent else None,
            sorted(b.name for b in o.data.bones) if o.type == "ARMATURE" else len(o.vertex_groups),
        ]
        for o in new
    }
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    out["orig_dims"] = {o.name: [round(x, 3) for x in o.dimensions] for o in bpy.data.collections["Hoodie"].objects}
    # rigid item on slender
    log(
        "rigid", bpy.ops.atelier.new_item("EXEC_DEFAULT", name="Crown", kind="RIGID", rigid_type="Hat", body_type="RTHRO_SLENDER")
    )
    crown = bpy.data.collections["Crown"]
    out["crown_objs"] = [o.name for o in crown.objects]

    class StubLayout:  # records what the Parts panel's rig box would draw
        def __init__(self, sink):
            self.sink = sink

        def box(self):
            return self

        def label(self, text="", icon=""):
            self.sink.append(("label", text))

        def operator(self, idname, **kw):
            self.sink.append(("op", idname, kw.get("text")))

    from atelier import ui

    drawn = []
    ui._draw_rig(StubLayout(drawn), coll, item.render_meshes(coll))
    ui._draw_rig(StubLayout(drawn), crown, item.render_meshes(crown))
    out["rig_ui"] = drawn
    out["rig_slender"] = rig_summary(bpy.data.collections["Atelier Reference: Rthro Slender"])
    out["crown_marker"] = [round(x, 3) for x in item.marker(crown).location]
    bpy.ops.mesh.primitive_cylinder_add(radius=0.4, depth=0.3, location=item.marker(crown).location)
    log("assign2", bpy.ops.atelier.assign_mesh())
    log("export2", item.export_item(ctx, crown, prefs))
    out["crown_fbx"] = fbx_summary(crown.atelier.last_export)
    # a rigid item switched to layered can get cages afterwards
    crown.atelier.kind = "LAYERED"
    bpy.context.scene.atelier.active_item = crown
    log("add_cages", bpy.ops.atelier.add_cages("EXEC_DEFAULT"))
    out["crown_after_cages"] = sorted((o.name, o.get("atelier_role")) for o in crown.objects)
    log("reset_cages", bpy.ops.atelier.add_cages("EXEC_DEFAULT"))
    out["crown_after_reset"] = sorted(o.name for o in crown.objects)
    out["hoodie_inner_hidden"] = item.cage(bpy.data.collections["Hoodie"], "inner").hide_viewport
    # second layered item on Rthro reuses the reference
    log("again", bpy.ops.atelier.new_item("EXEC_DEFAULT", name="Pants", kind="LAYERED", layered_type="Pants", body_type="RTHRO"))
    out["pants"] = [o.name for o in bpy.data.collections["Pants"].objects]
    out["ref_counts"] = {c.name: len(c.objects) for c in bpy.data.collections if c.name.startswith("Atelier Reference")}
    out["pants_marker"] = [round(x, 3) for x in item.marker(bpy.data.collections["Pants"]).location]
    # Classic mannequin, rigged by fitting
    log(
        "classic",
        bpy.ops.atelier.new_item("EXEC_DEFAULT", name="Tee", kind="LAYERED", layered_type="TShirt", body_type="CLASSIC"),
    )
    tee = bpy.data.collections["Tee"]
    cref = bpy.data.collections["Atelier Reference: Classic"]
    cb = mannequin.part_bounds(cref)
    out["classic_parts"] = sorted(cb)
    out["classic_extent"] = [
        [round(min(v[0][i] for v in cb.values()), 3) for i in range(3)],
        [round(max(v[1][i] for v in cb.values()), 3) for i in range(3)],
    ]
    out["classic_tee"] = sorted((o.name, o.get("atelier_role")) for o in tee.objects)
    out["rig_classic"] = rig_summary(cref)
    tme = item.cage(tee, "outer").data.copy()
    tshirt = bpy.data.objects.new("tshirt", tme)
    bpy.context.scene.collection.objects.link(tshirt)
    bpy.context.scene.atelier.active_item = tee
    ctx.view_layer.objects.active = tshirt
    log("assign_classic", bpy.ops.atelier.assign_mesh())
    out["classic_skin"] = [tshirt.parent.name if tshirt.parent else None, len(tshirt.vertex_groups)]
    log("export_classic", item.export_item(ctx, tee, prefs))
    out["classic_job"] = item.build_job(tee, tee.atelier.last_export).to_json()["bodyType"]
    # bridge
    bpy.context.scene.atelier.active_item = bpy.data.collections["Hoodie"]
    try:
        log("send", bpy.ops.atelier.send_to_studio())
    except RuntimeError as e:
        log("send blocked by validation", str(e).strip())
        from atelier import runtime as rt

        rt.start_bridge(prefs.bridge_port)
        rt.submit_job(item.build_job(bpy.data.collections["Hoodie"], coll.atelier.last_export))
    with urllib.request.urlopen("http://127.0.0.1:34999/atelier/v1/jobs?status=pending") as resp:
        out["bridge_jobs"] = json.loads(resp.read())
    runtime.stop_bridge()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(root, "atelier_test.blend"))
except Exception:
    out["error"] = traceback.format_exc()
json.dump(out, open(os.path.join(root, "devtest.json"), "w"), indent=1, default=str)
