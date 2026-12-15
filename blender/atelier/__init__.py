"""Atelier: Roblox layered clothing and rigid accessory tools for Blender.

Blender-dependent modules are imported inside register() so the pure-Python modules
(constants, geometry, checks, handoff, opencloud, bridge) stay importable by tests.
"""


def register():
    import bpy

    from . import operators, preferences, props, runtime, ui

    bpy.utils.register_class(preferences.AtelierPreferences)
    props.register()
    for cls in operators.classes + ui.classes:
        bpy.utils.register_class(cls)
    runtime.ensure_drain_timer()


def unregister():
    import bpy

    from . import operators, preferences, props, runtime, ui

    runtime.shutdown()
    for cls in reversed(operators.classes + ui.classes):
        bpy.utils.unregister_class(cls)
    props.unregister()
    bpy.utils.unregister_class(preferences.AtelierPreferences)
