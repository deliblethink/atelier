--!strict
-- Minimal dock widget UI built from plain instances (no UI library dependency).

local Widget = {}

local theme = settings().Studio.Theme :: any

local function color(item: Enum.StudioStyleGuideColor): Color3
	return theme:GetColor(item)
end

local function label(parent: Instance, text: string, order: number): TextLabel
	local l = Instance.new("TextLabel")
	l.BackgroundTransparency = 1
	l.Size = UDim2.new(1, 0, 0, 20)
	l.Font = Enum.Font.SourceSans
	l.TextSize = 15
	l.TextXAlignment = Enum.TextXAlignment.Left
	l.TextColor3 = color(Enum.StudioStyleGuideColor.MainText)
	l.TextWrapped = true
	l.Text = text
	l.LayoutOrder = order
	l.Parent = parent
	return l
end

local function textButton(parent: Instance, text: string, order: number): TextButton
	local b = Instance.new("TextButton")
	b.Size = UDim2.new(1, 0, 0, 24)
	b.Font = Enum.Font.SourceSansSemibold
	b.TextSize = 15
	b.Text = text
	b.TextColor3 = color(Enum.StudioStyleGuideColor.ButtonText)
	b.BackgroundColor3 = color(Enum.StudioStyleGuideColor.Button)
	b.BorderSizePixel = 0
	b.LayoutOrder = order
	b.Parent = parent
	return b
end

export type Ui = {
	log: (string) -> (),
	setConnected: (boolean, string?) -> (),
	setWaiting: ({ [string]: any }) -> (),
	onPortChanged: (number) -> (),
	onToggle: (string, boolean) -> (),
	onBuildWaiting: (string) -> (),
	onPollNow: () -> (),
}

function Widget.mount(dock: DockWidgetPluginGui, settings: { port: number, autoBuild: boolean, preview: boolean }): Ui
	local ui: Ui = {
		log = function() end,
		setConnected = function() end,
		setWaiting = function() end,
		onPortChanged = function() end,
		onToggle = function() end,
		onBuildWaiting = function() end,
		onPollNow = function() end,
	}

	local root = Instance.new("ScrollingFrame")
	root.Size = UDim2.fromScale(1, 1)
	root.CanvasSize = UDim2.new()
	root.AutomaticCanvasSize = Enum.AutomaticSize.Y
	root.ScrollBarThickness = 6
	root.BackgroundColor3 = color(Enum.StudioStyleGuideColor.MainBackground)
	root.BorderSizePixel = 0
	root.Parent = dock
	local pad = Instance.new("UIPadding")
	pad.PaddingLeft = UDim.new(0, 8)
	pad.PaddingRight = UDim.new(0, 8)
	pad.PaddingTop = UDim.new(0, 8)
	pad.Parent = root
	local layout = Instance.new("UIListLayout")
	layout.Padding = UDim.new(0, 6)
	layout.SortOrder = Enum.SortOrder.LayoutOrder
	layout.Parent = root

	local status = label(root, "Waiting for Blender...", 1)

	local portBox = Instance.new("TextBox")
	portBox.Size = UDim2.new(1, 0, 0, 24)
	portBox.Font = Enum.Font.SourceSans
	portBox.TextSize = 15
	portBox.Text = tostring(settings.port)
	portBox.PlaceholderText = "Bridge port"
	portBox.TextColor3 = color(Enum.StudioStyleGuideColor.MainText)
	portBox.BackgroundColor3 = color(Enum.StudioStyleGuideColor.InputFieldBackground)
	portBox.BorderSizePixel = 0
	portBox.LayoutOrder = 2
	portBox.Parent = root
	portBox.FocusLost:Connect(function()
		local n = tonumber(portBox.Text)
		if n and n >= 1024 and n <= 65535 then
			ui.onPortChanged(math.floor(n))
		else
			portBox.Text = tostring(settings.port)
		end
	end)

	local function toggle(key: string, text: string, order: number)
		local b = textButton(root, "", order)
		local function refresh()
			b.Text = `{if (settings :: any)[key] then "☑" else "☐"} {text}`
		end
		refresh()
		b.Activated:Connect(function()
			local value = not (settings :: any)[key]
			ui.onToggle(key, value)
			refresh()
		end)
	end
	toggle("autoBuild", "Build automatically", 3)
	toggle("preview", "Preview on mannequin", 4)

	textButton(root, "Check Now", 5).Activated:Connect(function()
		ui.onPollNow()
	end)

	local waitingFrame = Instance.new("Frame")
	waitingFrame.BackgroundTransparency = 1
	waitingFrame.Size = UDim2.new(1, 0, 0, 0)
	waitingFrame.AutomaticSize = Enum.AutomaticSize.Y
	waitingFrame.LayoutOrder = 6
	waitingFrame.Parent = root
	local waitingLayout = layout:Clone()
	waitingLayout.Parent = waitingFrame

	local logLabel = label(root, "", 7)
	logLabel.AutomaticSize = Enum.AutomaticSize.Y
	logLabel.TextYAlignment = Enum.TextYAlignment.Top
	logLabel.TextColor3 = color(Enum.StudioStyleGuideColor.DimmedText)
	local lines: { string } = {}

	ui.log = function(text: string)
		print("[Atelier] " .. text)
		table.insert(lines, 1, os.date("%H:%M:%S") .. "  " .. text)
		while #lines > 12 do
			table.remove(lines)
		end
		logLabel.Text = table.concat(lines, "\n")
	end

	ui.setConnected = function(ok: boolean, err: string?)
		if ok then
			status.Text = "● Connected to Blender"
			status.TextColor3 = Color3.fromRGB(80, 200, 120)
		else
			status.Text = "○ Blender not reachable. Start the bridge in Blender's Atelier panel."
			status.TextColor3 = color(Enum.StudioStyleGuideColor.WarningText)
			if err and string.find(err, "Http requests") then
				status.Text ..= " Allow HTTP access for this plugin when Studio asks."
			end
		end
	end

	ui.setWaiting = function(jobs: { [string]: any })
		for _, child in waitingFrame:GetChildren() do
			if child:IsA("GuiObject") then
				child:Destroy()
			end
		end
		local order = 0
		for id, job in jobs do
			order += 1
			label(waitingFrame, `{job.name}: import {job.fbxPath}, select it, then:`, order * 2)
			textButton(waitingFrame, `Build {job.name} from selection`, order * 2 + 1).Activated:Connect(function()
				ui.onBuildWaiting(id)
			end)
		end
	end

	return ui
end

return Widget
