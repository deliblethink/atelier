import bpy

from . import item, mannequin, runtime, validate
from .operators import active_item


class ATELIER_PT_main(bpy.types.Panel):
    bl_label = "Atelier"
    bl_idname = "ATELIER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Atelier"

    def draw(self, context):
        layout = self.layout
        row = layout.row(align=True)
        row.prop(context.scene.atelier, "active_item", text="")
        row.operator("atelier.new_item", text="", icon="ADD")
        coll = active_item(context)
        if coll is None:
            col = layout.column()
            col.scale_y = 1.4
            col.operator("atelier.new_item", text="New Accessory Item", icon="ADD")
            layout.label(text="Layered clothing items include the cages.", icon="INFO")
            layout.operator("atelier.add_mannequin", icon="ARMATURE_DATA")
            return
        s = coll.atelier
        col = layout.column()
        col.prop(s, "kind", text="")
        col.prop(s, "layered_type" if s.kind == "LAYERED" else "rigid_type")
        col.prop(s, "attachment")
        col.prop(s, "body_type")


class ATELIER_PT_parts(bpy.types.Panel):
    bl_label = "Parts"
    bl_parent_id = "ATELIER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Atelier"

    @classmethod
    def poll(cls, context):
        return active_item(context) is not None

    def draw(self, context):
        layout = self.layout
        coll = active_item(context)
        renders = item.render_meshes(coll)
        layout.label(text=f"Mesh: {renders[0].name if len(renders) == 1 else (len(renders) or 'none')}", icon="MESH_DATA")
        layout.operator("atelier.assign_mesh", icon="EYEDROPPER")
        _draw_rig(layout, coll, renders)
        if coll.atelier.kind == "LAYERED":
            missing = False
            for which in ("inner", "outer"):
                c = item.cage(coll, which)
                missing = missing or c is None
                row = layout.row(align=True)
                row.label(text=f"{which.title()} cage: {c.name if c else 'missing'}", icon="MOD_LATTICE" if c else "ERROR")
                if c is not None:
                    row.prop(c, "hide_viewport", text="", emboss=False)
            layout.operator(
                "atelier.add_cages",
                icon="ADD" if missing else "FILE_REFRESH",
                text="Add Clothing Cages" if missing else "Reset Cages to Template",
            )
        mk = item.marker(coll)
        layout.label(text=f"Attachment: {mk.name if mk else 'none'}", icon="EMPTY_AXIS")
        row = layout.row(align=True)
        row.operator("atelier.place_marker", icon="PIVOT_CURSOR")
        row.operator("atelier.toggle_reference", icon="HIDE_OFF", text="")


def _draw_rig(layout, coll, renders) -> None:
    from . import rigging

    rig = rigging.rig_for_body(coll.atelier.body_type)
    box = layout.box()
    if rig is None:
        box.label(text="Mannequin rig: none", icon="ERROR")
        ref = bpy.data.collections.get(mannequin.reference_collection_name(coll.atelier.body_type))
        if ref is not None and ref.get("atelier_rig_error"):
            box.label(text=str(ref["atelier_rig_error"])[:90])
        box.operator("atelier.rig_mannequin", icon="ARMATURE_DATA")
        return
    if rig.get(rigging.RIG_FIT_PROP) == "same_mesh":
        box.label(text="Rig: Roblox weights (Roxie, same mesh)", icon="ARMATURE_DATA")
    else:
        box.label(text="Rig: fitted from Rthro Slender", icon="ARMATURE_DATA")
        box.label(text="Not Roblox-authored for this body.", icon="INFO")
    if coll.atelier.kind != "LAYERED":
        return
    skinned = len(renders) == 1 and any(m.type == "ARMATURE" and m.object == rig for m in renders[0].modifiers)
    box.operator(
        "atelier.skin_to_body",
        icon="MOD_ARMATURE" if skinned else "ADD",
        text="Re-skin to Mannequin" if skinned else "Skin to Mannequin",
    )


class ATELIER_PT_export(bpy.types.Panel):
    bl_label = "Export & Upload"
    bl_parent_id = "ATELIER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Atelier"

    @classmethod
    def poll(cls, context):
        return active_item(context) is not None

    def draw(self, context):
        layout = self.layout
        coll = active_item(context)
        s = coll.atelier
        layout.operator("atelier.check", icon="CHECKMARK")
        layout.operator("atelier.export", icon="EXPORT")
        uploading = runtime.is_uploading(coll.name)
        layout.operator(
            "atelier.upload", icon="TIME" if uploading else "URL", text="Uploading..." if uploading else "Upload & Send to Studio"
        )
        layout.operator("atelier.send_to_studio", icon="LINKED")
        if s.asset_id:
            layout.prop(s, "asset_id")
        if s.status:
            box = layout.box()
            box.label(text=s.status[:120], icon="INFO")


class ATELIER_PT_validation(bpy.types.Panel):
    bl_label = "Validation"
    bl_parent_id = "ATELIER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Atelier"

    @classmethod
    def poll(cls, context):
        return active_item(context) is not None

    def draw(self, context):
        layout = self.layout
        issues = validate.results(active_item(context))
        layout.operator("atelier.check", text="Run Checks" if issues is None else "Check Again", icon="CHECKMARK")
        if issues is None:
            layout.label(text="Checks what Blender can; Studio has the final say.", icon="INFO")
            return
        if not issues:
            layout.label(text="No problems found.", icon="CHECKMARK")
            return
        col = layout.column(align=True)
        for n, issue in enumerate(issues):
            box = col.box()
            row = box.row(align=True)
            row.label(text=issue.code or "Export", icon="ERROR" if issue.level == "ERROR" else "INFO")
            if issue.indices or issue.target:
                row.operator("atelier.show_issue", text="Show", icon="RESTRICT_SELECT_OFF").index = n
            _wrap(box, issue.message, context)


def _wrap(layout, text: str, context, width_px: int | None = None) -> None:
    """Draw ``text`` as several labels wrapped to the sidebar width."""
    width = width_px or context.region.width
    chars = max(20, int(width / (7 * context.preferences.view.ui_scale)))
    words, line = text.split(), ""
    col = layout.column(align=True)
    col.scale_y = 0.8
    for w in words:
        if line and len(line) + 1 + len(w) > chars:
            col.label(text=line)
            line = w
        else:
            line = f"{line} {w}" if line else w
    if line:
        col.label(text=line)


class ATELIER_PT_bridge(bpy.types.Panel):
    bl_label = "Studio Bridge"
    bl_parent_id = "ATELIER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Atelier"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        srv = runtime.server()
        if srv and srv.running:
            layout.label(text=f"Listening on 127.0.0.1:{srv.port}", icon="CHECKMARK")
            layout.operator("atelier.bridge", text="Stop").action = "STOP"
        else:
            layout.label(text="Not running", icon="CANCEL")
            layout.operator("atelier.bridge", text="Start").action = "START"
        jobs = runtime.store().list()
        if jobs:
            box = layout.box()
            for j in jobs[-8:]:
                box.label(text=f"{j.name}: {j.status}", icon="FILE_3D")
            layout.operator("atelier.bridge", text="Clear Finished").action = "CLEAR"


classes = (ATELIER_PT_main, ATELIER_PT_parts, ATELIER_PT_export, ATELIER_PT_validation, ATELIER_PT_bridge)
