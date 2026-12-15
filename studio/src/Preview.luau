--!strict
-- Puts a copy of the built accessory on an R15 mannequin with the job's proportions.

local Players = game:GetService("Players")

local Constants = require(script.Parent.Constants)

local Preview = {}

function Preview.mannequin(bodyType: string, parent: Instance): (Model?, string?)
	local name = `AtelierMannequin_{bodyType}`
	local existing = parent:FindFirstChild(name)
	if existing and existing:IsA("Model") then
		return existing, nil
	end
	local scales = (Constants.BODY_TYPES :: any)[bodyType] or Constants.BODY_TYPES.Rthro
	local desc = Instance.new("HumanoidDescription")
	desc.BodyTypeScale = scales.BodyTypeScale
	desc.ProportionScale = scales.ProportionScale
	local ok, model = pcall(function()
		return (Players :: any):CreateHumanoidModelFromDescriptionAsync(desc, Enum.HumanoidRigType.R15)
	end)
	if not ok then
		-- Older Studio builds only have the non-Async name.
		ok, model = pcall(function()
			return (Players :: any):CreateHumanoidModelFromDescription(desc, Enum.HumanoidRigType.R15)
		end)
	end
	if not ok then
		return nil, tostring(model)
	end
	model.Name = name
	local root = model:FindFirstChild("HumanoidRootPart") :: BasePart?
	if root then
		root.Anchored = true
	end
	model:PivotTo(CFrame.new(0, 5, 0))
	model.Parent = parent
	return model, nil
end

function Preview.wear(model: Model, accessory: Accessory): string?
	local humanoid = model:FindFirstChildOfClass("Humanoid")
	if not humanoid then
		return "Mannequin has no Humanoid"
	end
	for _, child in model:GetChildren() do
		if child:IsA("Accessory") and child.Name == accessory.Name then
			child:Destroy()
		end
	end
	local ok, err = pcall(humanoid.AddAccessory, humanoid, accessory:Clone())
	return if ok then nil else tostring(err)
end

return Preview
