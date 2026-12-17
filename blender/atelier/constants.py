"""Static data shared by the add-on. Must not import bpy (unit tested outside Blender)."""

ADDON_VERSION = (0, 1, 0)

# ---------------------------------------------------------------------------
# Reference mannequins published by Roblox at
# https://create.roblox.com/docs/art/modeling/project-files
# They are downloaded at runtime and cached; they are not redistributed here.
# ---------------------------------------------------------------------------
_REFERENCE_BASE = "https://prod.docsiteassets.roblox.com/assets/art/reference-files/"

MANNEQUINS = {
    "RTHRO": {
        "label": "Rthro",
        "description": "Rthro Normal proportions",
        "url": _REFERENCE_BASE + "RthroMannequin_With-Cages.fbx",
        "filename": "RthroMannequin_With-Cages.fbx",
        "studio_body_type": "Rthro",
        # Roblox publishes no rigged Rthro Normal mannequin. Its rig is fitted from the
        # Rthro Slender rig below, part by part, and labeled as transferred in the UI.
        "rig_fit": "transferred",
    },
    "RTHRO_SLENDER": {
        "label": "Rthro Slender",
        "description": "Rthro Slender proportions",
        "url": _REFERENCE_BASE + "RthroSlenderMannequin_With-Cages.fbx",
        "filename": "RthroSlenderMannequin_With-Cages.fbx",
        "studio_body_type": "RthroSlender",
        # Roxie's body is the Rthro Slender mannequin mesh (same vertex count and order
        # for every part but the head), so her Roblox-authored weights apply directly.
        "rig_fit": "same_mesh",
    },
    "CLASSIC": {
        "label": "Classic",
        "description": "Classic proportions (about 4.75 studs tall)",
        "url": _REFERENCE_BASE + "ClassicMannequin_With-Cages.fbx",
        "filename": "ClassicMannequin_With-Cages.fbx",
        "studio_body_type": "Classic",
        # No rigged Classic mannequin is published either; fitted like Rthro Normal.
        "rig_fit": "transferred",
    },
}

# Roblox's rigged reference character used as the source of the R15 armature and
# skin weights. Listed on https://create.roblox.com/docs/avatar/resources.
RIG_SOURCE = {
    "label": "Roxie (Roblox reference character)",
    "url": _REFERENCE_BASE + "Roxie-HigherFidelity.zip",
    "filename": "Roxie-HigherFidelity.zip",
    "member": "Roxie/Roxie.fbx",
}
RIG_OBJECT_PREFIX = "Atelier Rig"

# R15 body parts as named in the mannequin files (``<Part>_Geo``).
BODY_PARTS = (
    "Head",
    "UpperTorso",
    "LowerTorso",
    "LeftUpperArm",
    "LeftLowerArm",
    "LeftHand",
    "RightUpperArm",
    "RightLowerArm",
    "RightHand",
    "LeftUpperLeg",
    "LeftLowerLeg",
    "LeftFoot",
    "RightUpperLeg",
    "RightLowerLeg",
    "RightFoot",
)

# The standard R15 skeleton (bone names Studio expects on bodies and layered clothing).
R15_BONES = ("Root", "HumanoidRootNode") + BODY_PARTS
R15_PARENTS = {
    "Root": None,
    "HumanoidRootNode": "Root",
    "LowerTorso": "HumanoidRootNode",
    "UpperTorso": "LowerTorso",
    "Head": "UpperTorso",
    "LeftUpperArm": "UpperTorso",
    "LeftLowerArm": "LeftUpperArm",
    "LeftHand": "LeftLowerArm",
    "RightUpperArm": "UpperTorso",
    "RightLowerArm": "RightUpperArm",
    "RightHand": "RightLowerArm",
    "LeftUpperLeg": "LowerTorso",
    "LeftLowerLeg": "LeftUpperLeg",
    "LeftFoot": "LeftLowerLeg",
    "RightUpperLeg": "LowerTorso",
    "RightLowerLeg": "RightUpperLeg",
    "RightFoot": "RightLowerLeg",
}
# Roblox allows at most 4 bone influences per vertex on skinned meshes.
MAX_BONE_INFLUENCES = 4

BODY_GEO_SUFFIX = "_Geo"
INNER_CAGE_SUFFIX = "_InnerCage"
OUTER_CAGE_SUFFIX = "_OuterCage"
# Name of the template clothing cages inside the mannequin files.
MANNEQUIN_CLOTHING_CAGE_PREFIX = "ClothingName"

# ---------------------------------------------------------------------------
# Accessory types (names match Enum.AccessoryType in Roblox).
# ---------------------------------------------------------------------------
LAYERED_TYPES = {
    "TShirt": "BodyFrontAttachment",
    "Shirt": "BodyFrontAttachment",
    "Sweater": "BodyFrontAttachment",
    "Jacket": "BodyFrontAttachment",
    "Pants": "WaistCenterAttachment",
    "Shorts": "WaistCenterAttachment",
    "DressSkirt": "WaistCenterAttachment",
    # Shoes aren't in Roblox's attachment table; these are the closest body attachments.
    "LeftShoe": "LeftFootAttachment",
    "RightShoe": "RightFootAttachment",
}

RIGID_TYPES = {
    "Hat": "HatAttachment",
    "Hair": "HairAttachment",
    "Face": "FaceFrontAttachment",
    "Neck": "NeckAttachment",
    "Shoulder": "RightShoulderAttachment",
    "Front": "BodyFrontAttachment",
    "Back": "BodyBackAttachment",
    "Waist": "WaistBackAttachment",
}

# Attachments a rigid accessory may use, and the body part each one lives on.
ATTACHMENTS = {
    "HatAttachment": "Head",
    "HairAttachment": "Head",
    "FaceFrontAttachment": "Head",
    "FaceCenterAttachment": "Head",
    "NeckAttachment": "UpperTorso",
    "BodyFrontAttachment": "UpperTorso",
    "BodyBackAttachment": "UpperTorso",
    "LeftCollarAttachment": "UpperTorso",
    "RightCollarAttachment": "UpperTorso",
    "LeftShoulderAttachment": "LeftUpperArm",
    "RightShoulderAttachment": "RightUpperArm",
    "WaistCenterAttachment": "LowerTorso",
    "WaistFrontAttachment": "LowerTorso",
    "WaistBackAttachment": "LowerTorso",
    "LeftFootAttachment": "LeftFoot",
    "RightFootAttachment": "RightFoot",
}

# ---------------------------------------------------------------------------
# Limits (see https://create.roblox.com/docs/art/marketplace/marketplace-policy
# and AvatarCreationService:GetValidationRules). These are advisory checks; the
# authoritative validation happens in Studio.
# ---------------------------------------------------------------------------
MAX_TRIANGLES_LAYERED = 4000
MAX_TRIANGLES_RIGID = 4000

# AvatarPartScaleType values the Accessory Fitting Tool / Importer set for each body scale.
AVATAR_PART_SCALE_TYPE = {"RTHRO": "ProportionsNormal", "RTHRO_SLENDER": "ProportionsSlender", "CLASSIC": "Classic"}


# ---------------------------------------------------------------------------
# Open Cloud
# ---------------------------------------------------------------------------
OPEN_CLOUD_ASSETS_URL = "https://apis.roblox.com/assets/v1/assets"
OPEN_CLOUD_OPERATIONS_URL = "https://apis.roblox.com/assets/v1/operations"

# ---------------------------------------------------------------------------
# Studio bridge
# ---------------------------------------------------------------------------
BRIDGE_DEFAULT_PORT = 34880
BRIDGE_API_PREFIX = "/atelier/v1"
HANDOFF_SCHEMA_VERSION = 1

# Custom property used to tag objects with their role in an item.
ROLE_PROP = "atelier_role"
ROLE_RENDER = "render"
ROLE_INNER_CAGE = "inner_cage"
ROLE_OUTER_CAGE = "outer_cage"
ROLE_ATTACHMENT = "attachment"
ROLE_REFERENCE = "reference"

REFERENCE_COLLECTION_PREFIX = "Atelier Reference"
