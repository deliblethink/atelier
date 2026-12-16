"""Run the Marketplace checks on an item inside Blender and show their results.

Builds :class:`validation.MeshData` from evaluated meshes (world space, in studs),
does the BVH queries the pure module can't, and keeps the last results per item so
the Validation panel can list them and select the faulty faces or vertices, the
way Studio's Visualizing UGC Validation outlines them.
"""

from __future__ import annotations

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import item
from .checks import Issue, check_item
from .validation import CAGE_MOVED_DISTANCE, MeshData, SpatialMetrics, Texture, islands, validate

INSIDE_TOLERANCE = 0.01  # studs; ignore vertices that only graze a surface
_results: dict[str, list[Issue]] = {}


def results(coll) -> list[Issue] | None:
    return _results.get(coll.name)


def clear(coll) -> None:
    _results.pop(coll.name, None)


def studs_per_unit(context, prefs) -> float:
    return float(getattr(prefs, "export_scale", 1.0)) * context.scene.unit_settings.scale_length


def _armature(obj):
    for mod in obj.modifiers:
        if mod.type == "ARMATURE" and mod.object is not None:
            return mod.object
    if obj.parent is not None and obj.parent.type == "ARMATURE" and obj.parent_type == "OBJECT":
        for mod in obj.modifiers:
            if mod.type == "ARMATURE":
                return obj.parent
    return None


def mesh_data(obj, depsgraph, scale: float) -> tuple[MeshData, bool]:
    """Return the mesh data and whether its indices match the original mesh (for selection)."""
    ev = obj.evaluated_get(depsgraph)
    me = ev.to_mesh()
    try:
        mw = obj.matrix_world
        verts = [tuple((mw @ v.co) * scale) for v in me.vertices]
        polys = [tuple(p.vertices) for p in me.polygons]
        me.calc_loop_triangles()
        tris = [tuple(t.vertices) for t in me.loop_triangles]
        tri_polys = [t.polygon_index for t in me.loop_triangles]
        tri_uvs = corner_uvs = None
        if me.uv_layers:
            uvd = me.uv_layers[0].data
            corner_uvs = [tuple(d.uv) for d in uvd]
            tri_uvs = [tuple(corner_uvs[li] for li in t.loops) for t in me.loop_triangles]
        colors = None
        for attr in getattr(me, "color_attributes", ()):
            colors = (colors or []) + [tuple(d.color) for d in attr.data]
        same_topology = len(me.vertices) == len(obj.data.vertices) and len(me.polygons) == len(obj.data.polygons)
    finally:
        ev.to_mesh_clear()

    weights = None
    arm = _armature(obj)
    if arm is not None:
        bones = {b.name for b in arm.data.bones}
        names = {g.index: g.name for g in obj.vertex_groups if g.name in bones}
        weights = [{names[g.group]: g.weight for g in v.groups if g.group in names} for v in obj.data.vertices]

    return (
        MeshData(
            name=obj.name,
            verts=verts,
            polys=polys,
            tris=tris,
            tri_polys=tri_polys,
            tri_uvs=tri_uvs,
            corner_uvs=corner_uvs,
            vertex_colors=colors,
            weights=weights,
        ),
        same_topology,
    )


def _tree(m: MeshData) -> BVHTree:
    return BVHTree.FromPolygons([Vector(v) for v in m.verts], m.polys, all_triangles=False)


def _signed_distance(tree: BVHTree, co: Vector) -> float:
    """Distance to the nearest face, negative when behind it (meshes should have outward normals)."""
    hit = tree.find_nearest(co)
    if hit[0] is None:
        return float("inf")
    loc, normal, _idx, dist = hit
    return -dist if (co - loc).dot(normal) < 0 else dist


def _self_intersections(m: MeshData, same_piece_only: bool) -> list[int]:
    tree = BVHTree.FromPolygons([Vector(v) for v in m.verts], m.tris)
    piece = None
    if same_piece_only:
        piece = [0] * len(m.verts)
        for n, comp in enumerate(islands(len(m.verts), m.polys)):
            for v in comp:
                piece[v] = n
    hits = set()
    for a, b in tree.overlap(tree):
        if a == b:
            continue
        ta, tb = m.tris[a], m.tris[b]
        if set(ta) & set(tb):
            continue  # neighbours touch by design
        if piece is not None and piece[ta[0]] != piece[tb[0]]:
            continue
        hits.add(a)
        hits.add(b)
    return sorted(hits)


def spatial_metrics(render: MeshData | None, inner: MeshData | None, outer: MeshData | None) -> SpatialMetrics:
    s = SpatialMetrics()
    rtree = _tree(render) if render is not None and render.polys else None
    if render is not None and outer is not None and outer.polys:
        otree = _tree(outer)
        s.render_outside_outer = [i for i, v in enumerate(render.verts) if _signed_distance(otree, Vector(v)) > INSIDE_TOLERANCE]
    if render is not None and inner is not None and inner.polys:
        itree = _tree(inner)
        s.render_inside_inner = [i for i, v in enumerate(render.verts) if _signed_distance(itree, Vector(v)) < -INSIDE_TOLERANCE]
    if inner is not None and outer is not None and len(inner.verts) == len(outer.verts):
        moved = [
            i
            for i, (a, b) in enumerate(zip(inner.verts, outer.verts, strict=True))
            if (Vector(a) - Vector(b)).length > CAGE_MOVED_DISTANCE
        ]
        s.cage_moved = moved
        if rtree is not None and moved:
            signed = [_signed_distance(rtree, Vector(outer.verts[i])) for i in moved]
            s.cage_moved_distance = [abs(d) for d in signed]
            s.cage_moved_inside = [i for i, d in zip(moved, signed, strict=True) if d < -INSIDE_TOLERANCE]
    if render is not None and render.tris:
        s.self_intersecting[render.name] = _self_intersections(render, same_piece_only=True)
    if outer is not None and outer.tris:
        s.self_intersecting[outer.name] = _self_intersections(outer, same_piece_only=False)
    return s


def _socket_role(node) -> str:
    """What an Image Texture node feeds, following one converter node."""
    seen = []
    for out in node.outputs:
        for link in out.links:
            seen.append(link.to_socket.name)
            to = link.to_node
            if to.type in ("NORMAL_MAP", "BUMP", "SEPARATE_COLOR", "SEPARATE_RGB", "MIX", "MIX_RGB", "MATH", "INVERT"):
                for o2 in to.outputs:
                    seen.extend(link2.to_socket.name for link2 in o2.links)
    names = " ".join(seen).lower()
    if "emission" in names:
        return "emission"
    if "normal" in names:
        return "normal"
    if "metal" in names:
        return "metalness"
    if "rough" in names:
        return "roughness"
    if "color" in names or "base" in names:
        return "color"
    return "other"


def textures(obj) -> list[Texture]:
    out: dict[str, Texture] = {}
    for slot in obj.material_slots:
        mat = slot.material
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue
        for node in mat.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image is not None and node.image.size[0] > 0:
                img = node.image
                role = _socket_role(node)
                prev = out.get(img.name)
                if prev is None or role == "emission":
                    out[img.name] = Texture(img.name, int(img.size[0]), int(img.size[1]), role)
    return list(out.values())


def run(context, coll, prefs) -> list[Issue]:
    """Basic export checks plus the Marketplace checks; caches and returns the issues."""
    issues = check_item(item.snapshot(context, coll))
    s = coll.atelier
    dg = context.evaluated_depsgraph_get()
    scale = studs_per_unit(context, prefs)
    renders = item.render_meshes(coll)
    unmappable: set[str] = set()

    def data(obj):
        if obj is None:
            return None
        m, same = mesh_data(obj, dg, scale)
        if not same:
            unmappable.add(obj.name)
        return m

    render = data(renders[0]) if len(renders) == 1 else None
    layered = s.kind == "LAYERED"
    inner = data(item.cage(coll, "inner")) if layered else None
    outer = data(item.cage(coll, "outer")) if layered else None
    mk = item.marker(coll)
    att = tuple(mk.matrix_world.translation * scale) if mk is not None else None
    issues += validate(
        kind=s.kind_key,
        accessory_type=s.accessory_type,
        attachment=s.attachment,
        body_type=s.body_type,
        render=render,
        inner=inner,
        outer=outer,
        attachment_pos=att,
        textures=textures(renders[0]) if len(renders) == 1 else [],
        spatial=spatial_metrics(render, inner, outer),
    )
    for i in issues:
        if i.target in unmappable:
            i.domain, i.indices = None, ()
    issues.sort(key=lambda i: i.level != "ERROR")
    _results[coll.name] = issues
    return issues


def show(context, issue: Issue) -> str | None:
    """Select the issue's faces/vertices in Edit Mode. Returns an error message or None."""
    obj = bpy.data.objects.get(issue.target or "")
    if obj is None or obj.type != "MESH":
        return "The object for this issue no longer exists."
    if context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for o in context.view_layer.objects:
        o.select_set(False)
    obj.hide_viewport = False
    obj.hide_set(False)
    obj.hide_select = False
    obj.select_set(True)
    context.view_layer.objects.active = obj
    if not issue.indices:
        return None
    me = obj.data
    idx = set(issue.indices)
    if issue.domain == "FACE":
        if max(idx) >= len(me.polygons):
            return "The mesh changed since the check; run Check again."
        me.polygons.foreach_set("select", [i in idx for i in range(len(me.polygons))])
        me.vertices.foreach_set("select", [False] * len(me.vertices))
        for i in idx:
            for v in me.polygons[i].vertices:
                me.vertices[v].select = True
        select_mode = (False, False, True)
    else:
        if max(idx) >= len(me.vertices):
            return "The mesh changed since the check; run Check again."
        me.vertices.foreach_set("select", [i in idx for i in range(len(me.vertices))])
        me.polygons.foreach_set("select", [False] * len(me.polygons))
        select_mode = (True, False, False)
    me.edges.foreach_set("select", [me.vertices[e.vertices[0]].select and me.vertices[e.vertices[1]].select for e in me.edges])
    context.tool_settings.mesh_select_mode = select_mode
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        bpy.ops.view3d.view_selected()
    except RuntimeError:
        pass  # no 3D view in this context (e.g. run from a script)
    return None
