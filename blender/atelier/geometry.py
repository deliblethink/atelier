"""Pure-Python geometry helpers (no bpy).

Blender: Z-up, the mannequins face -Y, so the character's left is +X.
Roblox:  Y-up, characters face -Z, so the character's left is -X.

Attachment placement normally travels *inside* the FBX as a ``<Name>_AtelierMarker``
mesh; the Studio plugin creates the Attachment at its position, so no conversion is needed.
:func:`blender_to_roblox_vector` is only used for the fallback offset written into
the handoff job; keep every axis conversion in this module so it can be corrected in
one place after checking in Studio.
"""

from __future__ import annotations

from .constants import ATTACHMENTS

Vec3 = tuple[float, float, float]
Bounds = tuple[Vec3, Vec3]  # (min, max)


def blender_to_roblox_vector(v: Vec3, studs_per_unit: float = 1.0) -> Vec3:
    """Convert a Blender direction/offset to Roblox space (Y-up, front = -Z)."""
    x, y, z = v
    s = studs_per_unit
    # Proper rotation: +X -> -X (left side), +Z (up) -> +Y, -Y (front) -> -Z.
    return (-x * s, z * s, y * s)


def attachment_marker_name(attachment: str) -> str:
    """``HatAttachment`` -> ``Hat_Att`` (the naming Roblox's templates use)."""
    base = attachment[: -len("Attachment")] if attachment.endswith("Attachment") else attachment
    return base + "_Att"


def export_marker_name(attachment: str) -> str:
    """Name the marker carries inside the FBX: ``HatAttachment`` -> ``Hat_AtelierMarker``.

    Deliberately not ``_Att``: Studio only turns ``_Att`` meshes into Attachments for some
    asset types and doesn't import them for rigid accessories, so a plain mesh name makes
    the marker arrive as a small MeshPart every time and the plugin reads its position.
    """
    base = attachment[: -len("Attachment")] if attachment.endswith("Attachment") else attachment
    return base + "_AtelierMarker"


def center(b: Bounds) -> Vec3:
    lo, hi = b
    return ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)


def merge_bounds(bounds: list[Bounds]) -> Bounds:
    lo = tuple(min(b[0][i] for b in bounds) for i in range(3))
    hi = tuple(max(b[1][i] for b in bounds) for i in range(3))
    return lo, hi  # type: ignore[return-value]


def attachment_position(name: str, part_bounds: dict[str, Bounds]) -> Vec3:
    """Estimate where a Roblox body attachment sits on a mannequin.

    ``part_bounds`` maps R15 part names (``Head``, ``UpperTorso``...) to world-space
    bounds in Blender coordinates. The estimate mirrors where Roblox places the
    attachments on R15 bodies closely enough to model against; final fitting is
    still done with the Accessory Fitting Tool in Studio.
    """
    if name not in ATTACHMENTS:
        raise KeyError(f"Unknown attachment {name!r}")
    part = ATTACHMENTS[name]
    if part not in part_bounds:
        raise KeyError(f"Mannequin has no {part} bounds")
    (x0, y0, z0), (x1, y1, z1) = part_bounds[part]
    cx, cy, cz = center(part_bounds[part])

    if name in ("HatAttachment", "HairAttachment"):
        return (cx, cy, z1)
    if name == "FaceCenterAttachment":
        return (cx, cy, cz)
    if name == "FaceFrontAttachment":
        return (cx, y0, cz)
    if name == "NeckAttachment":
        return (cx, cy, z1)
    if name == "BodyFrontAttachment":
        return (cx, y0, cz)
    if name == "BodyBackAttachment":
        return (cx, y1, cz)
    if name == "LeftCollarAttachment":
        return (cx + (x1 - x0) * 0.25, cy, z1)
    if name == "RightCollarAttachment":
        return (cx - (x1 - x0) * 0.25, cy, z1)
    if name in ("LeftShoulderAttachment", "RightShoulderAttachment"):
        return (cx, cy, z1)
    if name == "WaistCenterAttachment":
        return (cx, cy, cz)
    if name == "WaistFrontAttachment":
        return (cx, y0, cz)
    if name == "WaistBackAttachment":
        return (cx, y1, cz)
    if name in ("LeftFootAttachment", "RightFootAttachment"):
        return (cx, cy, z0)
    raise KeyError(name)  # pragma: no cover - guarded above
