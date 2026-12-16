import json

from atelier.handoff import Job, validate_job


def job(**kw):
    d = dict(
        name="Hoodie",
        kind="layered",
        accessory_type="Jacket",
        attachment="BodyFrontAttachment",
        body_type="Rthro",
        asset_id=123,
        inner_cage="Hoodie_InnerCage",
        outer_cage="Hoodie_OuterCage",
    )
    d.update(kw)
    return Job(**d)


def test_valid():
    assert validate_job(job()) == []


def test_json_is_camel_case_and_serialisable():
    data = job().to_json()
    json.dumps(data)
    assert data["accessoryType"] == "Jacket"
    assert data["assetId"] == 123
    assert data["schema"] == 1
    assert "innerCage" in data and "attachmentOffset" in data


def test_wrong_type_for_kind():
    assert validate_job(job(kind="rigid"))


def test_needs_source():
    assert validate_job(job(asset_id=None, fbx_path=None))


def test_layered_needs_cages():
    assert validate_job(job(inner_cage=None))


def test_part_scale_type_serialised():
    data = job(kind="rigid", accessory_type="Hat", attachment="HatAttachment", part_scale_type="ProportionsSlender").to_json()
    assert data["partScaleType"] == "ProportionsSlender"
