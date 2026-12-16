import pytest

from atelier.constants import BODY_PARTS, MAX_BONE_INFLUENCES, R15_BONES, R15_PARENTS
from atelier.rig import blend_weights, bone_part, clean_weights, fit_point, r15_bone_for, same_mesh


def test_r15_skeleton_is_consistent():
    assert set(R15_PARENTS) == set(R15_BONES)
    for bone, parent in R15_PARENTS.items():
        assert parent is None or parent in R15_BONES, bone


@pytest.mark.parametrize(
    ("bone", "expected"),
    [
        ("LeftUpperArm", "LeftUpperArm"),
        ("HumanoidRootNode", "HumanoidRootNode"),
        ("Spine", "UpperTorso"),
        ("Chest", "UpperTorso"),
        ("RightClavicle", "UpperTorso"),
        ("LeftHandIndex3", "LeftHand"),
        ("RightHandThumb1", "RightHand"),
        ("LeftToeBase", "LeftFoot"),
        ("RightToeBase", "RightFoot"),
        ("DynamicHead", "Head"),
        ("joint17", "Head"),
        ("LeftCheek", "Head"),
    ],
)
def test_r15_bone_for(bone, expected):
    assert r15_bone_for(bone) == expected


def test_clean_weights_merges_limits_and_normalizes():
    w = clean_weights(
        {
            "LeftHand": 0.2,
            "LeftHandIndex1": 0.2,
            "LeftLowerArm": 0.3,
            "Spine": 0.1,
            "Chest": 0.05,
            "Head": 0.02,
            "LeftUpperArm": 0.08,
            "Zero": 0.0,
        }
    )
    assert len(w) <= MAX_BONE_INFLUENCES
    assert w["LeftHand"] == pytest.approx(0.4 / sum(sorted([0.4, 0.3, 0.15, 0.08, 0.02], reverse=True)[:4]))
    assert "Head" not in w  # weakest dropped
    assert sum(w.values()) == pytest.approx(1.0)
    assert set(w) <= set(R15_BONES)


def test_clean_weights_empty():
    assert clean_weights({}) == {}
    assert clean_weights({"Head": 0.0}) == {}


def test_blend_weights():
    w = blend_weights([({"LeftUpperLeg": 1.0}, 0.25), ({"LeftLowerLeg": 1.0}, 0.75), ({"Head": 1.0}, 0.0)])
    assert w == {"LeftLowerLeg": pytest.approx(0.75), "LeftUpperLeg": pytest.approx(0.25)}


def test_fit_point_maps_between_boxes():
    src = ((0.0, 0.0, 0.0), (1.0, 2.0, 4.0))
    dst = ((10.0, 10.0, 10.0), (12.0, 11.0, 18.0))
    assert fit_point((0.5, 1.0, 1.0), src, dst) == pytest.approx((11.0, 10.5, 12.0))
    flat = ((0.0, 0.0, 0.0), (1.0, 0.0, 1.0))
    assert fit_point((0.0, 0.0, 0.0), flat, dst) == pytest.approx((10.0, 10.0, 10.0))


def test_bone_part_and_same_mesh():
    for p in BODY_PARTS:
        assert bone_part(p) == p
    assert bone_part("Root") == "LowerTorso"
    assert same_mesh({"Head": 3}, {"Head": 3}, "Head")
    assert not same_mesh({"Head": 3}, {"Head": 4}, "Head")
    assert not same_mesh({}, {"Head": 4}, "Head")


def test_every_mannequin_has_rig_fit_and_scale_type():
    from atelier.constants import AVATAR_PART_SCALE_TYPE, MANNEQUINS

    for key, info in MANNEQUINS.items():
        assert info["rig_fit"] in ("same_mesh", "transferred"), key
        assert key in AVATAR_PART_SCALE_TYPE, key
    assert AVATAR_PART_SCALE_TYPE["CLASSIC"] == "Classic"
