import bpy

from .constants import ATTACHMENTS, LAYERED_TYPES, MANNEQUINS, RIGID_TYPES

KIND_ITEMS = [
    ("LAYERED", "Layered Clothing", "Caged clothing that wraps around any body"),
    ("RIGID", "Rigid Accessory", "A rigid mesh attached to one body attachment point"),
]
LAYERED_ITEMS = [(k, k, f"Default attachment: {v}") for k, v in LAYERED_TYPES.items()]
RIGID_ITEMS = [(k, k, f"Default attachment: {v}") for k, v in RIGID_TYPES.items()]
ATTACHMENT_ITEMS = [(k, k.replace("Attachment", ""), f"On the {v}") for k, v in ATTACHMENTS.items()]
BODY_ITEMS = [(k, v["label"], v["description"]) for k, v in MANNEQUINS.items()]


def _sync_attachment(self, _context):
    table = LAYERED_TYPES if self.kind == "LAYERED" else RIGID_TYPES
    key = self.layered_type if self.kind == "LAYERED" else self.rigid_type
    self.attachment = table[key]


class AtelierItemSettings(bpy.types.PropertyGroup):
    """Stored on the item's Collection."""

    is_item: bpy.props.BoolProperty(default=False)
    kind: bpy.props.EnumProperty(name="Kind", items=KIND_ITEMS, update=_sync_attachment)
    layered_type: bpy.props.EnumProperty(name="Clothing Type", items=LAYERED_ITEMS, default="Jacket", update=_sync_attachment)
    rigid_type: bpy.props.EnumProperty(name="Accessory Type", items=RIGID_ITEMS, default="Hat", update=_sync_attachment)
    attachment: bpy.props.EnumProperty(name="Attachment", items=ATTACHMENT_ITEMS, default="BodyFrontAttachment")
    body_type: bpy.props.EnumProperty(name="Mannequin", items=BODY_ITEMS, default="RTHRO")
    asset_id: bpy.props.StringProperty(
        name="Asset ID", description="Roblox Model asset ID from the last upload; uploads add new versions to it"
    )
    last_export: bpy.props.StringProperty(name="Last Export", subtype="FILE_PATH")
    status: bpy.props.StringProperty(name="Status")

    @property
    def accessory_type(self) -> str:
        return self.layered_type if self.kind == "LAYERED" else self.rigid_type

    @property
    def kind_key(self) -> str:
        return "layered" if self.kind == "LAYERED" else "rigid"


def _poll_item(_self, collection):
    return collection.atelier.is_item


class AtelierSceneSettings(bpy.types.PropertyGroup):
    active_item: bpy.props.PointerProperty(name="Item", type=bpy.types.Collection, poll=_poll_item)


classes = (AtelierItemSettings, AtelierSceneSettings)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Collection.atelier = bpy.props.PointerProperty(type=AtelierItemSettings)
    bpy.types.Scene.atelier = bpy.props.PointerProperty(type=AtelierSceneSettings)


def unregister():
    del bpy.types.Scene.atelier
    del bpy.types.Collection.atelier
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
