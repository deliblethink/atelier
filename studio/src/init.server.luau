--!strict
-- Atelier Studio plugin: receives accessories from the Atelier Blender add-on and
-- builds Accessory instances the way the Accessory Fitting Tool does.

local ChangeHistoryService = game:GetService("ChangeHistoryService")
local Selection = game:GetService("Selection")

local AccessoryBuilder = require(script.AccessoryBuilder)
local Bridge = require(script.Bridge)
local Constants = require(script.Constants)
local Preview = require(script.Preview)
local Widget = require(script.Widget)

type Job = Bridge.Job

local plugin = plugin :: Plugin

local toolbar = plugin:CreateToolbar("Atelier")
local button = toolbar:CreateButton("Atelier", "Build accessories sent from Blender", "rbxassetid://7414445494")
button.ClickableWhenViewportHidden = true

local widgetInfo = DockWidgetPluginGuiInfo.new(Enum.InitialDockState.Right, false, false, 320, 420, 260, 240)
local dockOk, dockResult = pcall(function()
	return (plugin :: any):CreateDockWidgetPluginGuiAsync("AtelierWidget", widgetInfo)
end)
local dock: DockWidgetPluginGui = if dockOk
	then dockResult
	else (plugin :: any):CreateDockWidgetPluginGui("AtelierWidget", widgetInfo)
dock.Title = "Atelier"

local settings = {
	port = (plugin:GetSetting(Constants.SETTING_PORT) :: number?) or Constants.DEFAULT_PORT,
	autoBuild = plugin:GetSetting(Constants.SETTING_AUTOBUILD) ~= false,
	preview = plugin:GetSetting(Constants.SETTING_PREVIEW) ~= false,
}

local bridge = Bridge.new(settings.port)
local ui = Widget.mount(dock, settings)
local waiting: { [string]: Job } = {} -- jobs without an asset id, waiting for a manual import
local busy = false

local function outputFolder(): Folder
	local f = workspace:FindFirstChild(Constants.OUTPUT_FOLDER)
	if not (f and f:IsA("Folder")) then
		local new = Instance.new("Folder")
		new.Name = Constants.OUTPUT_FOLDER
		new.Parent = workspace
		f = new
	end
	return f :: Folder
end

local function buildJob(job: Job, source: Instance?, fromAsset: boolean)
	local recording = ChangeHistoryService:TryBeginRecording("Atelier: build " .. job.name)
	local ok, err = pcall(function()
		local src = source
		if fromAsset and job.assetId then
			local loaded, loadErr = AccessoryBuilder.loadAsset(job.assetId)
			if not loaded then
				error(loadErr)
			end
			src = loaded
		end
		assert(src, "No source model")
		local result, buildErr = AccessoryBuilder.build(job, src)
		if fromAsset and src then
			src:Destroy()
		end
		if not result then
			error(buildErr)
		end
		local folder = outputFolder()
		local previous = folder:FindFirstChild(job.name)
		if previous and previous:IsA("Accessory") then
			previous:Destroy()
		end
		local accessory = result.accessory
		accessory.Parent = folder
		local notes = table.clone(result.warnings)

		local ran, passed, reasons = AccessoryBuilder.validate(accessory)
		if ran then
			table.insert(
				notes,
				if passed then "UGC validation passed." else "UGC validation: " .. table.concat(reasons, "; ")
			)
		else
			table.insert(notes, "UGC validation not available from plugins: " .. (reasons[1] or "?"))
		end

		if settings.preview then
			local dummy, dummyErr = Preview.mannequin(job.bodyType, folder)
			if dummy then
				local wearErr = Preview.wear(dummy, accessory)
				if wearErr then
					table.insert(notes, "Preview failed: " .. wearErr)
				end
			else
				table.insert(notes, "Couldn't create preview mannequin: " .. tostring(dummyErr))
			end
		end

		Selection:Set({ accessory })
		local message = table.concat(notes, " ")
		bridge:report(job.id, "built", message, accessory:GetFullName())
		ui.log(`Built {job.name}. {message}`)
	end)
	if recording then
		ChangeHistoryService:FinishRecording(recording, Enum.FinishRecordingOperation.Commit)
	end
	if not ok then
		bridge:report(job.id, "failed", tostring(err))
		ui.log(`Failed {job.name}: {err}`)
	end
	waiting[job.id] = nil
	ui.setWaiting(waiting)
end

local function handleJob(job: Job)
	if job.schema ~= Constants.SCHEMA_VERSION then
		ui.log(`{job.name}: Blender add-on uses schema {job.schema}; update the plugin or add-on.`)
		return
	end
	if job.assetId then
		bridge:claim(job.id)
		buildJob(job, nil, true)
	else
		-- No upload: the FBX must be imported by hand (plugins can't run the 3D Importer).
		local source = AccessoryBuilder.findLocalSource(job, Selection:Get())
		if source then
			bridge:claim(job.id)
			buildJob(job, source, false)
		elseif not waiting[job.id] then
			waiting[job.id] = job
			ui.setWaiting(waiting)
			ui.log(`{job.name}: import {job.fbxPath} with File > Import 3D, then press Build.`)
		end
	end
end

local function poll()
	if busy then
		return
	end
	busy = true
	local ok, jobsOrErr = bridge:pendingJobs()
	ui.setConnected(ok, if ok then nil else jobsOrErr :: string)
	if ok and settings.autoBuild then
		for _, job in jobsOrErr :: { Job } do
			handleJob(job)
		end
	end
	busy = false
end

ui.onPortChanged = function(port: number)
	settings.port = port
	plugin:SetSetting(Constants.SETTING_PORT, port)
	bridge = Bridge.new(port)
end
ui.onToggle = function(key: string, value: boolean)
	(settings :: any)[key] = value
	plugin:SetSetting(if key == "autoBuild" then Constants.SETTING_AUTOBUILD else Constants.SETTING_PREVIEW, value)
end
ui.onBuildWaiting = function(id: string)
	local job = waiting[id]
	if not job then
		return
	end
	local source = AccessoryBuilder.findLocalSource(job, Selection:Get())
	if not source then
		ui.log(`{job.name}: select the imported model (it must contain a MeshPart named {job.renderMesh}).`)
		return
	end
	bridge:claim(job.id)
	buildJob(job, source, false)
end
ui.onPollNow = poll

button.Click:Connect(function()
	dock.Enabled = not dock.Enabled
end)
dock:GetPropertyChangedSignal("Enabled"):Connect(function()
	button:SetActive(dock.Enabled)
end)

local unloading = false
plugin.Unloading:Connect(function()
	unloading = true
end)

task.spawn(function()
	while not unloading do
		if dock.Enabled then
			poll()
		end
		task.wait(Constants.POLL_SECONDS)
	end
end)
