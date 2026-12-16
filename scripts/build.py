"""Package the Blender extension zip (and the Studio plugin if rojo is installed).

python scripts/build.py            -> dist/atelier-blender-<version>.zip, dist/Atelier.rbxm
"""

import os
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "blender", "atelier")
DIST = os.path.join(ROOT, "dist")


def addon_version() -> str:
    with open(os.path.join(ADDON, "blender_manifest.toml"), encoding="utf-8") as f:
        return re.search(r'^version = "([^"]+)"', f.read(), re.M).group(1)


def build_addon() -> str:
    out = os.path.join(DIST, f"atelier-blender-{addon_version()}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(ADDON)):
            if name.endswith((".py", ".toml")):
                z.write(os.path.join(ADDON, name), name)  # extension zips keep files at the root
    return out


def build_plugin() -> str | None:
    """Build the Studio plugin. Failure is a warning: the add-on zip is the main output."""
    rojo = shutil.which("rojo")
    if not rojo:
        print("warning: rojo not found; skipping the Studio plugin (run `rokit install`)", file=sys.stderr)
        return None
    out = os.path.join(DIST, "Atelier.rbxm")
    project = os.path.join(ROOT, "studio", "default.project.json")
    # Run from the repo root so a Rokit/Aftman shim finds the pinned version in rokit.toml.
    result = subprocess.run([rojo, "build", project, "-o", out], cwd=ROOT)
    if result.returncode != 0:
        print(
            "warning: the Studio plugin build failed; the Blender add-on zip above is still fine.\n"
            "         If rojo is a Rokit or Aftman shim, run `rokit install` in the repo root first.",
            file=sys.stderr,
        )
        return None
    return out


if __name__ == "__main__":
    os.makedirs(DIST, exist_ok=True)
    print(build_addon())
    plugin = build_plugin()
    if plugin:
        print(plugin)
