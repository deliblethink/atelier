import pytest

from atelier.constants import ATTACHMENTS, BODY_PARTS, LAYERED_TYPES, RIGID_TYPES
from atelier.geometry import attachment_marker_name, attachment_position, blender_to_roblox_vector, export_marker_name


def fake_bounds():
    # Simple stacked boxes facing -Y, left side at +X.
    b = {p: ((-0.5, -0.3, 0.0), (0.5, 0.3, 1.0)) for p in BODY_PARTS}
    b["Head"] = ((-0.4, -0.4, 5.0), (0.4, 0.4, 6.0))
    b["UpperTorso"] = ((-0.7, -0.4, 3.5), (0.7, 0.4, 5.0))
    b["LeftUpperArm"] = ((0.7, -0.2, 3.8), (1.1, 0.2, 4.9))
    b["RightUpperArm"] = ((-1.1, -0.2, 3.8), (-0.7, 0.2, 4.9))
    return b


def test_every_attachment_resolves():
    b = fake_bounds()
    for name in ATTACHMENTS:
        x, y, z = attachment_position(name, b)
        assert all(isinstance(v, float) for v in (x, y, z))


def test_default_attachments_are_known():
    for att in list(LAYERED_TYPES.values()) + list(RIGID_TYPES.values()):
        assert att in ATTACHMENTS


def test_positions():
    b = fake_bounds()
    assert attachment_position("HatAttachment", b) == (0.0, 0.0, 6.0)
    assert attachment_position("BodyFrontAttachment", b)[1] == -0.4  # front is -Y
    assert attachment_position("BodyBackAttachment", b)[1] == 0.4
    assert attachment_position("LeftShoulderAttachment", b)[0] > 0  # left is +X in Blender
    assert attachment_position("LeftCollarAttachment", b)[0] > 0
    assert attachment_position("RightCollarAttachment", b)[0] < 0


def test_unknown_attachment():
    with pytest.raises(KeyError):
        attachment_position("NopeAttachment", fake_bounds())


def test_axis_conversion_is_a_rotation():
    # front (-Y) -> -Z, up (+Z) -> +Y, character left (+X) -> -X
    assert blender_to_roblox_vector((0, -1, 0)) == (-0.0, 0, -1)
    assert blender_to_roblox_vector((0, 0, 1)) == (-0.0, 1, 0)
    assert blender_to_roblox_vector((1, 0, 0)) == (-1, 0, 0)
    assert blender_to_roblox_vector((1, 2, 3), 2.0) == (-2.0, 6.0, 4.0)


def test_marker_name():
    assert attachment_marker_name("HatAttachment") == "Hat_Att"
    assert attachment_marker_name("BodyFrontAttachment") == "BodyFront_Att"


def test_export_marker_name_avoids_att_suffix():
    assert export_marker_name("HatAttachment") == "Hat_AtelierMarker"
    assert not export_marker_name("BodyFrontAttachment").endswith("_Att")
