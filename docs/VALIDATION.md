# Marketplace validation in Blender

**Check** (in the Validation panel) runs two sets of checks:

* Atelier's export checks (`checks.py`), which block export.
* The parts of Roblox's [UGC validation](https://create.roblox.com/docs/marketplace/validation-system)
  that can run on Blender data (`validation.py` + `validate.py`). These are reported but
  don't block export, because Studio's validation stays the authority.

Each issue that points at geometry has a **Show** button that selects the faces or
vertices in Edit Mode. This is Atelier's version of the red outlines that Studio's
*Visualizing UGC Validation* beta draws.

Thresholds are the defaults Roblox documents (December 2026). Roblox doesn't publish the
formulas behind its 0–100 asset quality scores, so Atelier reports the percentages those
scores are built from.

## Replaces Roblox's Layered Accessory Validation Tool

Roblox's [Blender validation tool](https://create.roblox.com/docs/art/accessories/validation-tool)
(v1.0, 2022, Blender 3.0) is deprecated. What happened to its checks:

| Old check | In Atelier |
| --- | --- |
| Extra view layers | Dropped. Atelier exports only the item's objects. |
| Transforms frozen | Export check: unapplied rotation and scale. |
| Unused data / materials | Dropped. It doesn't affect the exported FBX. |
| Keyframes | Dropped. Atelier exports with `bake_anim=False`. |
| Attachment names and parent bones | The attachment marker is generated from the accessory type. |
| Cloth intersects outer/inner cage | Mesh outside outer cage; mesh inside inner cage. |
| Texture format (power of two, ≤1024) | Texture checks with the current 2048 limit. |

## Checks Blender can do

| Roblox check | Atelier | Level |
| --- | --- | --- |
| Triangle budget (4,000) | Export check | error |
| Single mesh | Export check | error |
| Zero-area triangles / `Measure_Degen_Triangles` | Triangles with area ≤ 1e-9 stud² | error |
| `Measure_Mesh_Watertight` | Open (boundary) edges, render mesh only | warning |
| `Measure_Mesh_Manifold` | Edges shared by 3+ faces | warning |
| No N-gons | Faces with 5+ sides | warning |
| `Measure_Vertex_Similarity` | Vertices within 1e-4 studs of each other | warning |
| `Measure_Mesh_Island_Volume` | More than 10 disconnected pieces (Roblox's limit for heads and bodies) | warning |
| `Measure_UV_Bound` | UVs outside 0–1 | warning |
| Zero-area UV triangles | Faces with no UV area | warning |
| Vertex colours must be white | Any non-white colour attribute | error |
| Rigid accessories must not be skinned | Armature modifier with weighted vertex groups | error |
| Layered accessories need skinning | Missing armature (fine if using automatic skinning transfer) | warning |
| Every vertex weighted | Unweighted vertices | error |
| Skinned only to R15 joints | Bones outside the R15 set | error |
| ≤4 bones per vertex | More than 4 influences | warning |
| Mesh size per accessory type and body scale | Bounding box measured from the attachment marker (layered 8×8×8; rigid per the published tables) | error |
| `Measure_Cage_UV` | Outer-cage UVs that differ from the inner cage's template UVs; fails above 100 | error / warning |
| `Measure_Mesh_Outside_OuterCage` | Render vertices outside the outer cage; fails above 65% | error / warning |
| `Measure_Cage_Mesh_Distance` | Moved outer-cage vertices more than 0.60 studs from the mesh, or inside it (fails above 30%) | error / warning |
| `Measure_Cage_Relevancy` | Share of moved outer-cage vertices within 0.60 studs of the mesh; fails under 10% | error / warning |
| `Measure_Triangle_Intersection` | Self-intersecting faces (render mesh: within one piece; cage: all); flagged above 20% | warning |
| Texture resolution | Larger than 2048 is an error; not 512 or 1024 square is a warning | error / warning |
| Emissive maps | An image feeding Emission (Trusted Creator Program only) | warning |

Assumptions to confirm against Studio:

* Cage distance and relevancy only count outer-cage vertices that were moved away from the
  inner cage. Otherwise every shirt would fail on the untouched leg vertices.
* Inside and outside tests use the nearest face's normal, so meshes need outward normals.
* The cage UV check compares the outer cage with the inner cage, which Atelier imports
  untouched from Roblox's template.

## Checks only Studio or Roblox's servers can do

* Instance schema, Attributes, tags, scripts, `AvatarPartScaleType`, `CollisionFidelity`,
  Transparency and Material. The Accessory Fitting Tool sets these.
* Hidden Surface Removal data, which the Accessory Fitting Tool generates.
* Layered clothing out of bounds after it deforms on an avatar.
* Opacity rendered from six directions.
* ML checks: `Measure_Texture_Complexity` and `Measure_Mesh_Island_ML`.
* Cage UVs in the right body region for the accessory type, and the minimum share of the
  primary area. Roblox doesn't publish the per-type UV maps.
* Thumbnail framing.
* Moderation, asset ownership, ContentIds, and Trusted Creator membership.
* The exact 0–100 asset quality scores.

Body, dynamic head and emote checks (FACS, landmarks, joints, animation curves) are outside
Atelier's scope.
