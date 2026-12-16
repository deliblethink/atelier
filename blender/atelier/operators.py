import bpy

from . import item, mannequin, runtime, validate
from .constants import MANNEQUINS
from .opencloud import Creator
from .preferences import get_prefs
from .props import BODY_ITEMS, KIND_ITEMS, LAYERED_ITEMS, RIGID_ITEMS


def active_item(context):
    coll = context.scene.atelier.active_item
    return coll if coll and coll.atelier.is_item else None


class _ItemOperator:
    @classmethod
    def poll(cls, context):
        return active_item(context) is not None


class ATELIER_OT_new_item(bpy.types.Operator):
    """Create a new accessory item with a reference mannequin (and cages for layered clothing)"""

    bl_idname = "atelier.new_item"
    bl_label = "New Accessory Item"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Name", default="MyAccessory")
    kind: bpy.props.EnumProperty(name="Kind", items=KIND_ITEMS)
    layered_type: bpy.props.EnumProperty(name="Clothing Type", items=LAYERED_ITEMS, default="Jacket")
    rigid_type: bpy.props.EnumProperty(name="Accessory Type", items=RIGID_ITEMS, default="Hat")
    body_type: bpy.props.EnumProperty(name="Mannequin", items=BODY_ITEMS)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "name")
        layout.prop(self, "kind", expand=True)
        layout.prop(self, "layered_type" if self.kind == "LAYERED" else "rigid_type")
        layout.prop(self, "body_type")

    def execute(self, context):
        acc = self.layered_type if self.kind == "LAYERED" else self.rigid_type
        try:
            coll = item.create_item(context, self.name, self.kind, self.body_type, acc)
        except mannequin.MannequinError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        coll.atelier.status = "Created. Model your mesh, then use 'Use Selected as Mesh'."
        self.report({"INFO"}, f"Created {coll.name}")
        return {"FINISHED"}


class ATELIER_OT_add_mannequin(bpy.types.Operator):
    """Add only the reference mannequin body, with no cages and no item. Use New Item for layered clothing"""

    bl_idname = "atelier.add_mannequin"
    bl_label = "Add Mannequin Only (No Cages)"
    bl_options = {"REGISTER", "UNDO"}

    body_type: bpy.props.EnumProperty(name="Mannequin", items=BODY_ITEMS)

    def execute(self, context):
        if bpy.data.collections.get(mannequin.reference_collection_name(self.body_type)):
            self.report({"INFO"}, "That mannequin is already in this file.")
            return {"CANCELLED"}
        try:
            mannequin.import_mannequin(context, self.body_type, want_reference=True)
        except mannequin.MannequinError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class ATELIER_OT_assign_mesh(_ItemOperator, bpy.types.Operator):
    """Use the active mesh as this item's render mesh (moves it into the item and renames it)"""

    bl_idname = "atelier.assign_mesh"
    bl_label = "Use Selected as Mesh"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        coll = active_item(context)
        obj = context.active_object
        if obj is None or obj.type != "MESH" or item.role(obj) not in (None, "render"):
            self.report({"ERROR"}, "Select the accessory mesh (not a cage, marker or mannequin part).")
            return {"CANCELLED"}
        for other in item.render_meshes(coll):
            if other is not obj:
                other.name = other.name + "_old"
                del other["atelier_role"]
                coll.objects.unlink(other)
                context.scene.collection.objects.link(other)
        item.assign_render_mesh(coll, obj)
        if coll.atelier.kind == "LAYERED":
            from . import rigging

            try:
                rigging.skin_to_body(obj, coll.atelier.body_type)
                self.report({"INFO"}, "Skinned to the mannequin rig. Re-run 'Skin to Mannequin' after big edits.")
            except rigging.RigError as e:
                self.report({"WARNING"}, f"Not skinned: {e} Studio will auto-skin it instead.")
        return {"FINISHED"}


class ATELIER_OT_skin_to_body(_ItemOperator, bpy.types.Operator):
    """Copy the mannequin's skin weights onto the item mesh (closest surface, 4 bones max) and bind it to the R15 rig"""

    bl_idname = "atelier.skin_to_body"
    bl_label = "Skin to Mannequin"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        coll = active_item(context)
        return coll is not None and coll.atelier.kind == "LAYERED" and len(item.render_meshes(coll)) == 1

    def execute(self, context):
        from . import rigging

        coll = active_item(context)
        try:
            rigging.skin_to_body(item.render_meshes(coll)[0], coll.atelier.body_type)
        except rigging.RigError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class ATELIER_OT_rig_mannequin(_ItemOperator, bpy.types.Operator):
    """Add the R15 armature and skin weights to this item's reference mannequin"""

    bl_idname = "atelier.rig_mannequin"
    bl_label = "Rig Mannequin"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        from . import rigging

        body = active_item(context).atelier.body_type
        ref = bpy.data.collections.get(mannequin.reference_collection_name(body))
        if ref is None:
            ref, _ = mannequin.import_mannequin(context, body, want_reference=True)
        try:
            rigging.build_rig(context, body, ref)
        except (rigging.RigError, mannequin.MannequinError) as e:
            ref["atelier_rig_error"] = str(e)[:300]
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if "atelier_rig_error" in ref:
            del ref["atelier_rig_error"]
        return {"FINISHED"}


class ATELIER_OT_add_cages(_ItemOperator, bpy.types.Operator):
    """Add Roblox's template inner and outer clothing cages to this item, replacing any existing ones"""

    bl_idname = "atelier.add_cages"
    bl_label = "Add Clothing Cages"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        coll = active_item(context)
        return coll is not None and coll.atelier.kind == "LAYERED"

    def invoke(self, context, event):
        coll = active_item(context)
        if item.cage(coll, "inner") or item.cage(coll, "outer"):
            return context.window_manager.invoke_confirm(
                self, event, title="Replace cages?", message="Your cage edits will be replaced by Roblox's template."
            )
        return self.execute(context)

    def execute(self, context):
        try:
            item.add_cages(context, active_item(context))
        except mannequin.MannequinError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class ATELIER_OT_place_marker(_ItemOperator, bpy.types.Operator):
    """Move the attachment marker to the estimated attachment point on the mannequin"""

    bl_idname = "atelier.place_marker"
    bl_label = "Reset Attachment Marker"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        item.place_marker(active_item(context))
        return {"FINISHED"}


class ATELIER_OT_check(_ItemOperator, bpy.types.Operator):
    """Run export checks and the Marketplace validation checks that work in Blender. Results are listed in the Validation panel"""

    bl_idname = "atelier.check"
    bl_label = "Check"

    def execute(self, context):
        coll = active_item(context)
        issues = validate.run(context, coll, get_prefs(context))
        errors = sum(1 for i in issues if i.level == "ERROR")
        if not issues:
            coll.atelier.status = "Check passed"
            self.report({"INFO"}, "No problems found.")
        else:
            coll.atelier.status = f"{errors} error(s), {len(issues) - errors} warning(s); see Validation"
            self.report({"ERROR"} if errors else {"WARNING"}, coll.atelier.status)
        return {"FINISHED"}


class ATELIER_OT_show_issue(_ItemOperator, bpy.types.Operator):
    """Select the faces or vertices this issue is about"""

    bl_idname = "atelier.show_issue"
    bl_label = "Show Issue"
    bl_options = {"REGISTER", "UNDO"}

    index: bpy.props.IntProperty()

    def execute(self, context):
        issues = validate.results(active_item(context)) or []
        if not 0 <= self.index < len(issues):
            self.report({"WARNING"}, "Run Check again.")
            return {"CANCELLED"}
        msg = validate.show(context, issues[self.index])
        if msg:
            self.report({"WARNING"}, msg)
            return {"CANCELLED"}
        self.report({"INFO"}, issues[self.index].message)
        return {"FINISHED"}


def _export(op, context, coll):
    issues = validate.run(context, coll, get_prefs(context))
    blocking = [i for i in issues if i.level == "ERROR" and not i.code]
    if blocking:
        for i in blocking:
            op.report({"ERROR"}, i.message)
        coll.atelier.status = "Export blocked by check errors"
        return None
    try:
        path = item.export_item(context, coll, get_prefs(context))
    except RuntimeError as e:
        op.report({"ERROR"}, str(e))
        return None
    marketplace = sum(1 for i in issues if i.level == "ERROR")
    coll.atelier.status = f"Exported {path}" + (f" ({marketplace} Marketplace error(s); see Validation)" if marketplace else "")
    return path


class ATELIER_OT_export(_ItemOperator, bpy.types.Operator):
    """Export the item as an FBX ready for Studio's 3D Importer"""

    bl_idname = "atelier.export"
    bl_label = "Export FBX"

    def execute(self, context):
        path = _export(self, context, active_item(context))
        if not path:
            return {"CANCELLED"}
        self.report({"INFO"}, f"Exported {path}")
        return {"FINISHED"}


class ATELIER_OT_upload(_ItemOperator, bpy.types.Operator):
    """Export, upload to Roblox as a Model via Open Cloud, then hand it to the Studio plugin"""

    bl_idname = "atelier.upload"
    bl_label = "Upload & Send to Studio"

    send_to_studio: bpy.props.BoolProperty(name="Send to Studio", default=True)

    @classmethod
    def poll(cls, context):
        coll = active_item(context)
        return coll is not None and not runtime.is_uploading(coll.name)

    def execute(self, context):
        prefs = get_prefs(context)
        if not prefs.api_key or not prefs.creator_id.isdigit():
            self.report({"ERROR"}, "Set an Open Cloud API key and creator ID in the add-on preferences.")
            return {"CANCELLED"}
        coll = active_item(context)
        path = _export(self, context, coll)
        if not path:
            return {"CANCELLED"}
        job = None
        if self.send_to_studio:
            job = item.build_job(coll, path)
            _ensure_bridge(prefs)
        creator = Creator("group" if prefs.creator_kind == "GROUP" else "user", int(prefs.creator_id))
        asset_id = int(coll.atelier.asset_id) if coll.atelier.asset_id.isdigit() else None
        runtime.start_upload(coll.name, path, prefs.api_key, creator, asset_id, job)
        coll.atelier.status = "Uploading new version..." if asset_id else "Uploading..."
        return {"FINISHED"}


def _ensure_bridge(prefs):
    srv = runtime.server()
    if (srv is None or not srv.running) and prefs.bridge_autostart:
        runtime.start_bridge(prefs.bridge_port)


class ATELIER_OT_send_to_studio(_ItemOperator, bpy.types.Operator):
    """Export and queue the item for the Studio plugin without uploading.
    Studio then asks you to import the FBX with the 3D Importer, and finishes setup"""

    bl_idname = "atelier.send_to_studio"
    bl_label = "Send to Studio (No Upload)"

    def execute(self, context):
        coll = active_item(context)
        path = _export(self, context, coll)
        if not path:
            return {"CANCELLED"}
        prefs = get_prefs(context)
        try:
            _ensure_bridge(prefs)
        except OSError as e:
            self.report({"ERROR"}, f"Couldn't start the Studio bridge: {e}")
            return {"CANCELLED"}
        runtime.submit_job(item.build_job(coll, path))
        runtime.ensure_drain_timer()
        coll.atelier.status = "Queued for Studio"
        return {"FINISHED"}


class ATELIER_OT_bridge(bpy.types.Operator):
    """Start or stop the localhost bridge the Atelier Studio plugin connects to"""

    bl_idname = "atelier.bridge"
    bl_label = "Studio Bridge"

    action: bpy.props.EnumProperty(items=[("START", "Start", ""), ("STOP", "Stop", ""), ("CLEAR", "Clear Finished", "")])

    def execute(self, context):
        if self.action == "START":
            try:
                runtime.start_bridge(get_prefs(context).bridge_port)
            except OSError as e:
                self.report({"ERROR"}, f"Couldn't start the bridge: {e}")
                return {"CANCELLED"}
            runtime.ensure_drain_timer()
        elif self.action == "STOP":
            runtime.stop_bridge()
        else:
            runtime.store().clear_finished()
        return {"FINISHED"}


class ATELIER_OT_toggle_reference(bpy.types.Operator):
    """Show or hide the reference mannequins"""

    bl_idname = "atelier.toggle_reference"
    bl_label = "Toggle Mannequin"

    def execute(self, context):
        for key in MANNEQUINS:
            coll = bpy.data.collections.get(mannequin.reference_collection_name(key))
            if coll:
                coll.hide_viewport = not coll.hide_viewport
        return {"FINISHED"}


classes = (
    ATELIER_OT_new_item,
    ATELIER_OT_add_mannequin,
    ATELIER_OT_assign_mesh,
    ATELIER_OT_skin_to_body,
    ATELIER_OT_rig_mannequin,
    ATELIER_OT_add_cages,
    ATELIER_OT_place_marker,
    ATELIER_OT_check,
    ATELIER_OT_export,
    ATELIER_OT_upload,
    ATELIER_OT_send_to_studio,
    ATELIER_OT_bridge,
    ATELIER_OT_toggle_reference,
    ATELIER_OT_show_issue,
)
