# Atelier

Blender + Roblox Studio tools for making **layered clothing** and **rigid accessories**.

* **Blender add-on** (`blender/atelier`): starts an item from Roblox's Rthro or Rthro Slender
  mannequin with only what accessory work needs (reference body, clothing cages, attachment
  marker), checks it, exports FBX, and uploads to Roblox with Open Cloud.
* **Studio plugin** (`studio/`): picks up items from Blender and builds the Accessory the
  way the Accessory Fitting Tool does (Handle, Attachment, WrapLayer), validates it, and
  previews it on a mannequin.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how it fits together and what Roblox
does and doesn't let a plugin automate.

## Install

**Blender 4.2+**: build or download `atelier-blender-<version>.zip`, then
*Edit > Preferences > Get Extensions > ⌄ > Install from Disk*. The panel is in the 3D
View sidebar (N) under **Atelier**.

**Studio**: `rojo build studio/default.project.json -o Atelier.rbxm`, then copy it to your
Studio Plugins folder (*Plugins tab > Plugins Folder*). Allow HTTP access to `localhost`
when Studio asks.

Tooling versions (rojo, stylua, selene) are pinned in `rokit.toml` at the repo root; run
`rokit install` there once.

## Use

1. *Atelier > +*: name the item, pick **Layered Clothing** or **Rigid Accessory**, its type
   and the mannequin. The mannequin is downloaded once and cached, and comes rigged: an R15
   armature with skin weights from Roblox's Roxie reference character (Roblox's own weights on
   Rthro Slender; fitted from Slender on Rthro Normal and Classic, which Roblox publishes no rig for).
2. Model your mesh, select it, **Use Selected as Mesh**. Layered clothing is then skinned to
   the mannequin rig (**Re-skin to Mannequin** after big edits). For layered clothing, edit the
   `<Item>_OuterCage` to enclose the clothing; leave the inner cage on the body. Don't add or
   delete cage vertices.
3. **Check**, then **Upload & Send to Studio** (needs an Open Cloud API key with the
   *assets* read+write permission and your user or group ID in the add-on preferences),
   or **Send to Studio (No Upload)** and import the FBX in Studio yourself.
4. In Studio, open the Atelier widget. The accessory appears in `Workspace.Atelier`, worn by
   a preview mannequin. Fine-tune in the Accessory Fitting Tool if needed, then publish.

Re-uploading an item adds a new version to the same asset ID.

## Develop

```
pip install pytest ruff
scripts/check.sh            # what CI runs on every pull request
```

`scripts/check.sh` runs ruff, pytest and the build, then the Studio checks (stylua, selene,
rojo) if Rokit's tools are installed, then the smoke tests inside real Blender if it finds
Blender (on PATH, or set `BLENDER=/path/to/blender`). Name a target to run just that part:
`scripts/check.sh python`, `studio` or `blender`. On Windows, run it from Git Bash.

The Blender smoke tests download Roblox's mannequins on first run and write what they find
to `.devtest/check/*.json`; `tests/blender_expect.py` then checks those results. CI runs them
on Blender 4.2 (the oldest supported) and the newest LTS.
