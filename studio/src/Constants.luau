--!strict
-- Shared constants. Keep in sync with blender/atelier/constants.py.

local Constants = {}

Constants.PLUGIN_VERSION = "0.1.0"
Constants.SCHEMA_VERSION = 1
Constants.DEFAULT_PORT = 34880
Constants.API_PREFIX = "/atelier/v1"
Constants.POLL_SECONDS = 2
Constants.OUTPUT_FOLDER = "Atelier"

-- Body proportions for the preview mannequin (HumanoidDescription scales).
Constants.BODY_TYPES = {
	Rthro = { BodyTypeScale = 1, ProportionScale = 0 },
	RthroSlender = { BodyTypeScale = 1, ProportionScale = 1 },
	Classic = { BodyTypeScale = 0, ProportionScale = 0 },
}

-- Settings keys (plugin:GetSetting / SetSetting)
Constants.SETTING_PORT = "AtelierPort"
Constants.SETTING_AUTOBUILD = "AtelierAutoBuild"
Constants.SETTING_PREVIEW = "AtelierPreview"

return Constants
