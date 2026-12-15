import os
import tempfile

import bpy


def cache_dir(*sub: str) -> str:
    """Per-user writable folder for downloads and exports."""
    base = None
    try:  # Blender 4.2+ extensions
        base = bpy.utils.extension_path_user(__package__, path="", create=True)
    except (AttributeError, ValueError, RuntimeError):
        pass
    if not base:
        base = os.path.join(tempfile.gettempdir(), "atelier")
    path = os.path.join(base, *sub)
    os.makedirs(path, exist_ok=True)
    return path
