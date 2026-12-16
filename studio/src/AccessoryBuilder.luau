--!strict
--[[
	Builds the same Accessory hierarchy the Accessory Fitting Tool generates, from a
	model that came out of Blender (either inserted by asset id after an Open Cloud
	upload, or imported by hand with the 3D Importer):

	Accessory (AccessoryType)
	└─ Handle (MeshPart: the render mesh)
	   ├─ <Attachment> (e.g. BodyFrontAttachment, HatAttachment)
	   ├─ WrapLayer (layered only: outer cage = CageMesh, inner cage = ReferenceMesh)
	   └─ SurfaceAppearance (kept if the import produced one)

	The Accessory Fitting Tool itself has no scripting API, so this does not open it;
	open it on the result to fine-tune fit or cages.
]]

local AvatarCreationService = game:GetService("AvatarCreationService")
local InsertService = game:GetService("InsertService")

local Bridge = require(script.Parent.Bridge)

type Job = Bridge.Job

local AccessoryBuilder = {}

local function findByName(root: Instance, name: string?, className: string?): Instance?
	if not name then
		return nil
	end
	for _, d in root:GetDescendants() do
		if d.Name == name and (className == nil or d:IsA(className)) then
			return d
		end
	end
	return nil
end

-- Names the Blender add-on's attachment marker can arrive with:
-- "BodyFront_AtelierMarker" (current exports; always imported as a small MeshPart, since
-- Studio doesn't import attachments from external tools for rigid accessories),
-- "BodyFront_Att" (older exports), or the attachment name itself.
local function markerNames(attachment: string): { [string]: boolean }
	local base = string.gsub(attachment, "Attachment$", "")
	return { [base .. "_AtelierMarker"] = true, [base .. "_Att"] = true, [attachment] = true }
end

local function findMarker(root: Instance, job: Job): Instance?
	local names = markerNames(job.attachment)
	for _, d in root:GetDescendants() do
		if (d:IsA("Attachment") or d:IsA("BasePart")) and names[d.Name] then
			return d
		end
	end
	return nil
end

local function markerWorldCFrame(marker: Instance): CFrame
	if marker:IsA("Attachment") then
		return marker.WorldCFrame
	end
	return (marker :: BasePart).CFrame
end

--- Load the uploaded Model asset. Returns a container Model or an error.
function AccessoryBuilder.loadAsset(assetId: number): (Instance?, string?)
	local ok, result = pcall(InsertService.LoadAsset, InsertService, assetId)
	if ok and result then
		return result, nil
	end
	local ok2, objects = pcall(function()
		return game:GetObjects(`rbxassetid://{assetId}`)
	end)
	if ok2 and objects and #objects > 0 then
		local holder = Instance.new("Model")
		holder.Name = `Asset_{assetId}`
		for _, o in objects do
			o.Parent = holder
		end
		return holder, nil
	end
	return nil, `Couldn't load asset {assetId}: {tostring(result)}`
end

--- Find a model that contains the job's render mesh: the selection first, then Workspace.
function AccessoryBuilder.findLocalSource(job: Job, selection: { Instance }): Instance?
	for _, sel in selection do
		if sel.Name == job.renderMesh and sel:IsA("MeshPart") then
			return sel.Parent
		end
		if findByName(sel, job.renderMesh, "MeshPart") then
			return sel
		end
	end
	local found = findByName(workspace, job.renderMesh, "MeshPart")
	if found and not found:FindFirstAncestorOfClass("Accessory") then
		return found.Parent
	end
	return nil
end

local function setMesh(wrap: WrapLayer, which: "Cage" | "Reference", part: MeshPart)
	-- Prefer Content (works for unpublished meshes from the 3D Importer), fall back to ids.
	local ok = pcall(function()
		(wrap :: any)[which .. "MeshContent"] = (part :: any).MeshContent
	end)
	if not ok then
		(wrap :: any)[which .. "MeshId"] = part.MeshId
	end
end

local function stripHandle(handle: MeshPart)
	for _, child in handle:GetChildren() do
		if not (child:IsA("SurfaceAppearance") or child:IsA("WrapLayer")) then
			child:Destroy()
		end
	end
	handle.Name = "Handle"
	-- Marketplace requirements (layered + rigid specifications): Plastic, opaque.
	handle.Material = Enum.Material.Plastic
	handle.Transparency = 0
	handle.Anchored = false
	handle.CanCollide = false
	handle.CanTouch = false
	handle.CanQuery = false
	handle.Massless = true
end

export type BuildResult = {
	accessory: Accessory,
	warnings: { string },
}

--- Build an Accessory from ``source``. ``source`` is not modified.
function AccessoryBuilder.build(job: Job, source: Instance): (BuildResult?, string?)
	local warnings = {}
	local render = findByName(source, job.renderMesh, "MeshPart") :: MeshPart?
	if not render then
		return nil, `No MeshPart named "{job.renderMesh}" in the imported model.`
	end

	local accessoryType = (Enum.AccessoryType :: any)[job.accessoryType]
	if not accessoryType then
		return nil, `Unknown AccessoryType "{job.accessoryType}".`
	end

	local accessory = Instance.new("Accessory")
	accessory.Name = job.name
	accessory.AccessoryType = accessoryType

	local handle = render:Clone()
	stripHandle(handle)
	handle.Parent = accessory

	-- Attachment
	local attachment = Instance.new("Attachment")
	attachment.Name = job.attachment
	local marker = findMarker(source, job)
	if marker then
		attachment.CFrame = render.CFrame:ToObjectSpace(CFrame.new(markerWorldCFrame(marker).Position))
	elseif job.attachmentOffset then
		local o = job.attachmentOffset
		attachment.Position = Vector3.new(o[1], o[2], o[3])
		table.insert(warnings, "Attachment marker not found in the import; used the offset sent by Blender.")
	else
		table.insert(warnings, "No attachment position available; attachment placed at the mesh origin.")
	end
	attachment.Parent = handle

	-- Body scale the rigid accessory was made for, as the Accessory Fitting Tool and the
	-- Importer's Rig Scale option record it.
	if job.kind == "rigid" and job.partScaleType then
		local scaleType = Instance.new("StringValue")
		scaleType.Name = "AvatarPartScaleType"
		scaleType.Value = job.partScaleType
		scaleType.Parent = handle
	end

	if job.kind == "layered" then
		local wrap = handle:FindFirstChildOfClass("WrapLayer")
		if not wrap then
			local inner = findByName(source, job.innerCage, "MeshPart") :: MeshPart?
			local outer = findByName(source, job.outerCage, "MeshPart") :: MeshPart?
			if not (inner and outer) then
				accessory:Destroy()
				return nil, `Missing cage MeshParts "{job.innerCage}" / "{job.outerCage}".`
			end
			local newWrap = Instance.new("WrapLayer")
			setMesh(newWrap, "Cage", outer)
			setMesh(newWrap, "Reference", inner)
			newWrap.CageOrigin = render.CFrame:ToObjectSpace(outer.CFrame)
			newWrap.ReferenceOrigin = render.CFrame:ToObjectSpace(inner.CFrame)
			newWrap.Parent = handle
			wrap = newWrap
		end
		local w = wrap :: WrapLayer
		w.Order = job.wrapOrder or 1
		local autoSkin = (Enum.WrapLayerAutoSkin :: any)[job.autoSkin or "EnabledOverride"]
		if autoSkin then
			w.AutoSkin = autoSkin
		end
	end

	return { accessory = accessory, warnings = warnings }, nil
end

--- Run Roblox's UGC validation where Studio allows it. Returns (ran, passed, reasons).
function AccessoryBuilder.validate(accessory: Accessory): (boolean, boolean, { string })
	local ok, passed, reasons = pcall(function()
		return (AvatarCreationService :: any):ValidateUGCAccessoryAsync(nil, accessory, accessory.AccessoryType)
	end)
	if not ok then
		return false, false, { tostring(passed) }
	end
	local list = {}
	if typeof(reasons) == "table" then
		for _, r in reasons do
			table.insert(list, tostring(r))
		end
	elseif reasons ~= nil then
		table.insert(list, tostring(reasons))
	end
	return true, passed == true, list
end

return AccessoryBuilder
