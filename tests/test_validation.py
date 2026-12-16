from atelier.validation import (
    CAGE_MAX_INCORRECT_UVS,
    MeshData,
    SpatialMetrics,
    Texture,
    check_cage_uvs,
    check_mesh,
    check_size,
    check_spatial,
    check_textures,
    islands,
    similar_vertices,
    size_limit,
    validate,
)


def cube(name="Hat", size=1.0, offset=(0.0, 0.0, 0.0), uv=True):
    h = size / 2
    ox, oy, oz = offset
    verts = [(ox + x * h, oy + y * h, oz + z * h) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    polys = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    m = MeshData(name=name, verts=verts, polys=polys)
    if uv:
        quad = [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)]
        m.corner_uvs = quad * 6
        m.tri_uvs = [(quad[0], quad[1], quad[2]), (quad[0], quad[2], quad[3])] * 6
    return m


def codes(issues):
    return {i.code for i in issues}


def test_clean_cube_passes():
    assert check_mesh(cube(), "rigid") == []


def test_open_mesh_not_watertight():
    m = cube()
    m = MeshData(name="Hat", verts=m.verts, polys=m.polys[:-1])
    issues = check_mesh(m, "rigid")
    w = [i for i in issues if i.code == "Measure_Mesh_Watertight"]
    assert w and w[0].level == "WARNING" and w[0].domain == "VERT" and len(w[0].indices) == 4


def test_non_manifold_edge():
    m = cube()
    verts = m.verts + [(0.0, 0.0, 3.0)]
    polys = m.polys + [(0, 1, 8)]  # third face on edge 0-1
    assert "Measure_Mesh_Manifold" in codes(check_mesh(MeshData("Hat", verts, polys), "rigid"))


def test_zero_area_triangle_is_error():
    verts = [(0, 0, 0), (1, 0, 0), (2, 0, 0)]
    issues = check_mesh(MeshData("Hat", verts, [(0, 1, 2)]), "rigid")
    d = [i for i in issues if i.code == "Measure_Degen_Triangles"]
    assert d and d[0].level == "ERROR" and d[0].indices == (0,)


def test_ngon_warning():
    verts = [(0, 0, 0), (1, 0, 0), (1.5, 1, 0), (0.5, 1.5, 0), (-0.5, 1, 0)]
    assert "N-gons" in codes(check_mesh(MeshData("Hat", verts, [(0, 1, 2, 3, 4)]), "rigid"))


def test_similar_vertices():
    assert similar_vertices([(0, 0, 0), (0.00001, 0, 0), (1, 1, 1)]) == [0, 1]
    m = cube()
    m.verts.append(m.verts[0])
    m.polys.append((8, 1, 3))
    assert "Measure_Vertex_Similarity" in codes(check_mesh(MeshData("Hat", m.verts, m.polys), "rigid"))


def test_islands():
    assert len(islands(6, [(0, 1, 2), (3, 4, 5)])) == 2
    many = MeshData(
        "Hat",
        [(i * 2.0 + dx, dy, 0.0) for i in range(12) for dx, dy in ((0, 0), (1, 0), (0, 1))],
        [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(12)],
    )
    w = [i for i in check_mesh(many, "rigid") if i.code == "Measure_Mesh_Island_Volume"]
    assert w and "12 disconnected" in w[0].message


def test_uv_out_of_bounds():
    m = cube()
    m.corner_uvs = [(1.5, 0.5)] + m.corner_uvs[1:]
    m.tri_uvs = [((1.5, 0.5), (0.9, 0.1), (0.9, 0.9))] + m.tri_uvs[1:]
    issues = [i for i in check_mesh(m, "rigid") if i.code == "Measure_UV_Bound"]
    assert issues and issues[0].indices == (0,)


def test_vertex_colours_must_be_white():
    m = cube()
    m.vertex_colors = [(1, 1, 1, 1)] * 7 + [(1, 0, 0, 1)]
    assert "Vertex colour" in codes(check_mesh(m, "rigid"))
    m.vertex_colors = [(1, 1, 1, 1)] * 8
    assert check_mesh(m, "rigid") == []


def test_rigid_must_not_be_skinned():
    m = cube()
    m.weights = [{"Head": 1.0}] * 8
    assert any(i.code == "Skinning" and i.level == "ERROR" for i in check_mesh(m, "rigid"))


def test_layered_skinning_rules():
    m = cube("Jacket")
    assert any(i.code == "Skinning" and i.level == "WARNING" for i in check_mesh(m, "layered"))
    m.weights = [{"UpperTorso": 1.0}] * 8
    assert check_mesh(m, "layered") == []
    m.weights = [{}] + [{"UpperTorso": 1.0}] * 6 + [{"Spine": 1.0}]
    issues = check_mesh(m, "layered")
    assert any("no bone weights" in i.message for i in issues)
    assert any("non-R15" in i.message for i in issues)
    m.weights = [{b: 0.2 for b in ("Head", "UpperTorso", "LowerTorso", "LeftHand", "RightHand")}] * 8
    assert any("more than 4" in i.message for i in check_mesh(m, "layered"))


def test_cages_skip_watertight_checks():
    m = cube("Jacket_OuterCage")
    m = MeshData(m.name, m.verts, m.polys[:-1])
    assert check_mesh(m, "layered", is_cage=True) == []


def test_size_limits():
    assert size_limit("layered", "Jacket", "BodyFrontAttachment", "RTHRO") == ((4, 4),) * 3
    hair = size_limit("rigid", "Hair", "HairAttachment", "RTHRO")
    assert hair[1] == (1.875, 1.25)  # Y: 1.875 down, 1.25 up
    assert size_limit("rigid", "Shoulder", "NeckAttachment", "RTHRO_SLENDER")[0] == (6.05 / 2, 6.05 / 2)
    assert size_limit("rigid", "Shoulder", "LeftCollarAttachment", "RTHRO")[0] == (2.95 / 2, 2.95 / 2)


def test_bounding_box_from_attachment():
    hat = cube(size=1.0)
    assert check_size(hat, (0, 0, 0), "rigid", "Hat", "HatAttachment", "RTHRO") == []
    big = cube(size=3.0)
    issues = check_size(big, (0, 0, 0), "rigid", "Hat", "HatAttachment", "RTHRO")
    assert issues and issues[0].level == "ERROR" and "X" in issues[0].message
    # Hair box isn't centred: 1.25 studs up (Blender +Z) but 1.875 down.
    tall_up = cube(size=1.0, offset=(0, 0, 1.0))  # top at +1.5
    assert check_size(tall_up, (0, 0, 0), "rigid", "Hair", "HairAttachment", "RTHRO")
    low = cube(size=1.0, offset=(0, 0, -1.2))  # bottom at -1.7
    assert check_size(low, (0, 0, 0), "rigid", "Hair", "HairAttachment", "RTHRO") == []


def test_cage_uvs_against_inner():
    inner = cube("J_InnerCage")
    outer = cube("J_OuterCage")
    assert check_cage_uvs(inner, outer) == []
    outer.corner_uvs = [(0.5, 0.5)] * len(outer.corner_uvs)
    w = check_cage_uvs(inner, outer)
    assert w and w[0].level == "WARNING"  # 24 wrong UVs is under Roblox's limit
    many = 2 * CAGE_MAX_INCORRECT_UVS
    inner.corner_uvs = [(0.0, 0.0)] * many
    outer.corner_uvs = [(1.0, 1.0)] * many
    inner.polys = outer.polys = [(0, 1, 2, 3)] * (many // 4)
    assert check_cage_uvs(inner, outer)[0].level == "ERROR"


def test_textures():
    assert check_textures([Texture("a", 1024, 1024)]) == []
    assert check_textures([Texture("a", 4096, 4096)])[0].level == "ERROR"
    assert "power of two" in check_textures([Texture("a", 1000, 1000)])[0].message
    assert any("Trusted Creator" in i.message for i in check_textures([Texture("e", 512, 512, "emission")]))


def test_spatial_thresholds():
    render, inner, outer = cube("J"), cube("J_InnerCage"), cube("J_OuterCage")
    ok = SpatialMetrics(render_outside_outer=[], cage_moved=[0, 1], cage_moved_distance=[0.1, 0.2], cage_moved_inside=[])
    assert check_spatial(render, inner, outer, ok) == []

    out = SpatialMetrics(render_outside_outer=list(range(6)))  # 75% of 8 verts > 65%
    assert check_spatial(render, inner, outer, out)[0].level == "ERROR"
    out = SpatialMetrics(render_outside_outer=[0])
    assert check_spatial(render, inner, outer, out)[0].level == "WARNING"

    far = SpatialMetrics(cage_moved=[0, 1, 2], cage_moved_distance=[0.1, 0.9, 0.9], cage_moved_inside=[])
    got = {(i.code, i.level) for i in check_spatial(render, inner, outer, far)}
    assert ("Measure_Cage_Mesh_Distance", "ERROR") in got
    assert ("Measure_Cage_Relevancy", "WARNING") in got  # 33% relevant >= 10%

    irrelevant = SpatialMetrics(cage_moved=list(range(20)), cage_moved_distance=[0.1] + [5.0] * 19, cage_moved_inside=[])
    assert ("Measure_Cage_Relevancy", "ERROR") in {(i.code, i.level) for i in check_spatial(render, inner, outer, irrelevant)}

    inside = SpatialMetrics(cage_moved=[0, 1], cage_moved_distance=[0.1, 0.1], cage_moved_inside=[0])
    assert check_spatial(render, inner, outer, inside)[0].level == "ERROR"  # 50% > 30%

    untouched = SpatialMetrics(cage_moved=[])
    assert "identical to the inner cage" in check_spatial(render, inner, outer, untouched)[0].message

    selfx = SpatialMetrics(self_intersecting={"J": [0, 1]})
    i = check_spatial(render, inner, outer, selfx)[0]
    assert i.code == "Measure_Triangle_Intersection" and i.domain == "FACE" and i.indices == (0,)


def test_validate_layered_end_to_end():
    issues = validate(
        kind="layered",
        accessory_type="Jacket",
        attachment="BodyFrontAttachment",
        body_type="RTHRO",
        render=cube("Jacket"),
        inner=cube("Jacket_InnerCage"),
        outer=cube("Jacket_OuterCage"),
        attachment_pos=(0, 0, 0),
        textures=[Texture("t", 1024, 1024)],
    )
    assert codes(issues) == {"Skinning"}  # only the "not skinned" hint
