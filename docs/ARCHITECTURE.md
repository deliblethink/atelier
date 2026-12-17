# Architecture

Atelier is two tools that talk to each other:

```
blender/atelier/   Blender extension (Python, Blender 4.2+)
studio/            Roblox Studio plugin (Luau, built with Rojo)
shared/            JSON contract between them (handoff.schema.json)
tests/             pytest for the add-on's pure-Python modules
scripts/build.py   builds dist/atelier-blender-<v>.zip and dist/Atelier.rbxm
```

## Workflow

```
Blender                                         Roblox Studio
───────                                         ─────────────
New Item (Layered / Rigid, Rthro / Slender)
  └ downloads Roblox mannequin FBX, keeps
    reference body + clothing cages, adds an
    attachment marker
Model / fit mesh, edit outer cage
Check → Export FBX
Upload (Open Cloud, Model)  ──asset id──┐
                                         ▼
Bridge  http://127.0.0.1:34880 ◄──poll── Atelier plugin
                                         ├ InsertService:LoadAsset(assetId)
                                         ├ build Accessory / Handle / Attachment / WrapLayer
                                         ├ AvatarCreationService:ValidateUGCAccessoryAsync (if allowed)
                                         ├ preview on an Rthro / Rthro Slender R15 mannequin
                                         └ POST result ──► status shown in Blender
```

Without an upload ("Send to Studio (No Upload)") the plugin waits for you to import the
FBX with **File > Import 3D**, then builds from the selection.

## Roblox conventions checked against the docs (2026-12)

| Convention | Status | Atelier |
|---|---|---|
| `<Name>_InnerCage` / `<Name>_OuterCage` cage names | current, required for layered | used |
| `_Att` meshes become Attachments on import | current **only for meshes with cage data** (layered accessories, bodies). Not supported for rigid accessories | marker exported as `<Name>_AtelierMarker`; the plugin creates the Attachment for both kinds |
| Attachment names per accessory type | current (tops: `BodyFrontAttachment`, bottoms: `WaistCenterAttachment`; shoes aren't listed) | used; shoes default to the foot attachments |
| `AvatarPartScaleType` (`ProportionsNormal` / `ProportionsSlender`) | current, set by the fitting tool / Importer Rig Scale | added under the Handle for rigid items |
| Handle `Material = Plastic`, `Transparency = 0` | Marketplace requirement | set by the plugin |
| FBX **Apply Scalings: FBX Unit Scale** | current recommendation | used |
| Rigging layered clothing in Blender | optional; automatic skinning transfer is supported. If skinned: R15 bone names, max 4 influences, Armature parent > bones + mesh, cages outside it | skinned to the mannequin rig by default (see below); `WrapLayer.AutoSkin = EnabledOverride` stays as the fallback |

Sources: rigid and layered accessory specifications and export pages on
create.roblox.com/docs, and the Blender guide's "Adjust scale (FBX)".

## What gets kept from the mannequin files

Roblox only publishes the Rthro mannequins as FBX
(`RthroMannequin_With-Cages.fbx`, `RthroSlenderMannequin_With-Cages.fbx`). Checked contents:

| In the file | Used for | Atelier |
|---|---|---|
| `Body_Parts` → 15 `<Part>_Geo` | the body itself | kept, locked, in `Atelier Reference: <body>` |
| `Cages for clothing creation` → `ClothingName_InnerCage/_OuterCage` | layered clothing cages | kept, renamed `<Item>_InnerCage/_OuterCage` |
| `Cages for body creation` → 15 `<Part>_OuterCage` | making custom bodies | removed |
| empties, `|Scene` actions, lambert materials | importer leftovers | removed |

`ClassicMannequin_With-Cages.fbx` has the same layout, except that its clothing cages are named
plain `_InnerCage` / `_OuterCage` and have 1362 vertices (the Rthro template has 1358); both
counts pass the cage check. Classic rigid items get `AvatarPartScaleType = Classic`.

None of these files has an armature or attachment points. The two files also use different parent
transforms (100x / 0.01x scales, different rotations), so kept meshes have their world
transform baked into the mesh data. Attachment positions are estimated from the body part
bounds (`geometry.attachment_position`); the final fit happens in Studio.

## Mannequin rig and skin weights

None of the Rthro mannequin files (plain or with cages) has an armature or vertex groups.
Roblox's rigged characters on the Resources page were checked (December 2026):

| Source | Body | Matches | Atelier |
|---|---|---|---|
| `Roxie-HigherFidelity.zip` → `Roxie.fbx` | Rthro Slender mesh | 14 of 15 parts have the Rthro Slender mannequin's exact vertex count and order (positions within ~0.02 studs; the upper torso is sculpted differently, the head is a dynamic head) | weights copied by vertex index; head by closest surface. Shown as *Roblox weights* |
| `Mannequin-HigherFidelity.zip` | a different, taller body (~6.9 studs) | no Rthro mannequin | not used |
| — | Rthro Normal | Roblox publishes no rigged Rthro Normal mannequin | Roxie's rig fitted part by part (bounding boxes) and weights transferred by closest surface. Shown as *fitted from Rthro Slender, not Roblox-authored* |
| — | Classic | `ClassicMannequin_With-Cages.fbx` has no armature or weights either | fitted the same way as Rthro Normal |

Roxie's extra bones (Spine, Chest, clavicles, fingers, toes, ~90 face bones) are folded into the
17 R15 bones, 4 influences max (`rig.clean_weights`). The rig is built into
`Atelier Reference: <body>` as `Atelier Rig: <body>`; a failure leaves the body unrigged and stores
the reason as `atelier_rig_error`. *Use Selected as Mesh* on a layered item copies the body's
weights onto the item (closest surface, barycentric) and parents it to the rig with an Armature
modifier; the export then includes the armature.

The files are downloaded at runtime from `prod.docsiteassets.roblox.com` and cached in the
extension's user folder; they're not redistributed in this repo.

## Why the Studio side is a plugin, and its limits

* The **Accessory Fitting Tool has no scripting API**: a plugin can't open it, feed it a
  mesh, or press "Generate". Atelier rebuilds the hierarchy it produces instead.
* **Plugins can't run the 3D Importer** or read local files, so the mesh reaches Studio by
  Open Cloud upload (`assetType: Model` from FBX) + `InsertService:LoadAsset`, or by a
  manual import.
* **Publishing the accessory to the Marketplace stays manual**: there is no edit-mode API
  for it (`AvatarCreationService:PromptCreateAvatarAssetAsync` needs a live player).
* Plugins may call `localhost` via `HttpService` (Studio asks once for permission), which is
  how the bridge works, like Rojo.

## Units and axes

The mannequins import at 1 Blender unit = 1 stud. Atelier exports FBX the way Roblox's
accessory export guides say: **Apply Scalings: FBX Unit Scale**, scale 1.0, `-Z` forward /
`Y` up (Blender's defaults), no leaf bones, textures embedded. That writes the same unit
scale (100) and vertex values as Roblox's own mannequin FBX, and re-imports at the same size. The attachment position travels inside the
FBX as a small `<Name>_AtelierMarker` mesh parented to the render mesh (shown as `<Name>_Att`
in Blender). It is deliberately not named `_Att`: Studio doesn't import attachments from
external tools for rigid accessories, so the marker always arrives as a MeshPart and the
plugin creates the Attachment at its position. The plugin needs no axis conversion. `geometry.blender_to_roblox_vector` is the single place for the
fallback conversion.

## Credits

Upload flow modeled on Roblox's MIT-licensed reference add-on
[Roblox/roblox-blender-plugin](https://github.com/Roblox/roblox-blender-plugin). Atelier uses an
Open Cloud API key and the standard library instead of OAuth2 + bundled dependencies; OAuth
login can be added later.

## Validation

See [VALIDATION.md](VALIDATION.md) for which Marketplace checks run in Blender and which only Studio can do.
