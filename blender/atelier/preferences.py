import bpy

from .constants import BRIDGE_DEFAULT_PORT


def get_prefs(context=None) -> "AtelierPreferences":
    context = context or bpy.context
    return context.preferences.addons[__package__].preferences


class AtelierPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    api_key: bpy.props.StringProperty(
        name="Open Cloud API Key",
        description="Roblox Open Cloud API key with the 'assets' read and write permission. "
        "Stored in Blender's user preferences in plain text",
        subtype="PASSWORD",
    )
    creator_kind: bpy.props.EnumProperty(
        name="Upload As",
        items=[("USER", "User", "Upload to your own account"), ("GROUP", "Group", "Upload to a group you can manage")],
        default="USER",
    )
    creator_id: bpy.props.StringProperty(name="Creator ID", description="Roblox user ID or group ID that owns uploads")
    export_dir: bpy.props.StringProperty(
        name="Export Folder",
        description="Where FBX files are written. Empty uses the add-on's cache folder",
        subtype="DIR_PATH",
    )
    export_scale: bpy.props.FloatProperty(
        name="FBX Export Scale",
        description="Global scale applied on FBX export. The mannequins are modeled at 1 Blender unit = 1 stud",
        default=1.0,
        min=0.0001,
        max=1000.0,
    )
    bridge_port: bpy.props.IntProperty(
        name="Studio Bridge Port",
        default=BRIDGE_DEFAULT_PORT,
        min=1024,
        max=65535,
        description="Localhost port the Atelier Studio plugin polls",
    )
    bridge_autostart: bpy.props.BoolProperty(
        name="Start Bridge Automatically",
        default=True,
        description="Start the Studio bridge when an item is first sent to Studio",
    )

    def draw(self, context):
        layout = self.layout
        box = layout.box()
        box.label(text="Roblox Open Cloud", icon="URL")
        box.prop(self, "api_key")
        row = box.row()
        row.prop(self, "creator_kind", expand=True)
        box.prop(self, "creator_id")
        box.operator("wm.url_open", text="Create an API key", icon="URL").url = "https://create.roblox.com/dashboard/credentials"
        box = layout.box()
        box.label(text="Export", icon="EXPORT")
        box.prop(self, "export_dir")
        box.prop(self, "export_scale")
        box = layout.box()
        box.label(text="Studio Bridge", icon="LINKED")
        box.prop(self, "bridge_port")
        box.prop(self, "bridge_autostart")
