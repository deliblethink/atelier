from atelier.checks import TEMPLATE_CAGE_VERTS, ItemSnapshot, MeshInfo, check_item, has_errors


def mesh(name, **kw):
    d = dict(verts=100, faces=90, tris=180, uv_layers=1)
    d.update(kw)
    return MeshInfo(name=name, **d)


def cage(name, **kw):
    d = dict(verts=TEMPLATE_CAGE_VERTS, faces=1356, tris=2700, uv_layers=1, uv_signature=42)
    d.update(kw)
    return MeshInfo(name=name, **d)


def layered(**kw):
    d = dict(
        name="Hoodie",
        kind="layered",
        render_meshes=[mesh("Hoodie")],
        inner_cage=cage("Hoodie_InnerCage"),
        outer_cage=cage("Hoodie_OuterCage"),
        has_attachment_marker=True,
    )
    d.update(kw)
    return ItemSnapshot(**d)


def test_clean_layered_item_passes():
    assert check_item(layered()) == []


def test_missing_cage_is_error():
    issues = check_item(layered(outer_cage=None))
    assert has_errors(issues)


def test_cage_topology_mismatch():
    issues = check_item(layered(outer_cage=cage("Hoodie_OuterCage", verts=1000)))
    assert any("topology" in i.message for i in issues)


def test_cage_uv_mismatch():
    issues = check_item(layered(outer_cage=cage("Hoodie_OuterCage", uv_signature=7)))
    assert any("UVs differ" in i.message for i in issues)


def test_triangle_limit():
    assert has_errors(check_item(layered(render_meshes=[mesh("Hoodie", tris=999999)])))


def test_multiple_meshes():
    assert has_errors(check_item(layered(render_meshes=[mesh("A"), mesh("B")])))


def test_no_uv():
    assert has_errors(check_item(layered(render_meshes=[mesh("Hoodie", uv_layers=0)])))


def test_rigid_item_ignores_cages_and_warns():
    item = ItemSnapshot(
        name="Crown", kind="rigid", render_meshes=[mesh("Crown")], inner_cage=cage("x"), has_attachment_marker=True
    )
    issues = check_item(item)
    assert not has_errors(issues)
    assert any("don't use cages" in i.message for i in issues)


def test_bad_name():
    assert has_errors(check_item(layered(name="my hoodie!")))


def test_classic_cage_template_count_is_accepted():
    classic = dict(verts=1362)
    issues = check_item(layered(inner_cage=cage("Hoodie_InnerCage", **classic), outer_cage=cage("Hoodie_OuterCage", **classic)))
    assert not any("vertices" in i.message for i in issues)
