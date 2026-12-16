--!strict
-- Talks to the Blender add-on's localhost bridge (see blender/atelier/bridge.py).

local HttpService = game:GetService("HttpService")

local Constants = require(script.Parent.Constants)

export type Job = {
	id: string,
	name: string,
	kind: "layered" | "rigid",
	accessoryType: string,
	attachment: string,
	bodyType: string,
	assetId: number?,
	fbxPath: string?,
	renderMesh: string?,
	innerCage: string?,
	outerCage: string?,
	attachmentOffset: { number }?,
	partScaleType: string?,
	wrapOrder: number,
	autoSkin: string,
	status: string,
	message: string,
	schema: number,
}

local Bridge = {}
Bridge.__index = Bridge

export type Bridge = typeof(setmetatable({} :: { port: number }, Bridge))

function Bridge.new(port: number): Bridge
	return setmetatable({ port = port }, Bridge)
end

function Bridge._request(self: Bridge, method: string, path: string, body: any?): (boolean, any)
	local request: any = {
		Url = `http://localhost:{self.port}{Constants.API_PREFIX}{path}`,
		Method = method,
		Headers = { ["Content-Type"] = "application/json" },
		Body = if body ~= nil then HttpService:JSONEncode(body) else nil,
	}
	local ok, response = pcall(HttpService.RequestAsync, HttpService, request)
	if not ok then
		return false, tostring(response)
	end
	if not response.Success then
		return false, `HTTP {response.StatusCode}: {response.Body}`
	end
	local decodedOk, decoded = pcall(HttpService.JSONDecode, HttpService, response.Body or "")
	if not decodedOk then
		return false, "Invalid JSON from Blender"
	end
	return true, decoded
end

function Bridge.ping(self: Bridge): (boolean, any)
	return self:_request("GET", "/ping")
end

function Bridge.pendingJobs(self: Bridge): (boolean, { Job } | string)
	local ok, data = self:_request("GET", "/jobs?status=pending")
	if not ok then
		return false, data
	end
	return true, data.jobs
end

function Bridge.claim(self: Bridge, id: string): (boolean, any)
	return self:_request("POST", `/jobs/{id}/claim`, {})
end

function Bridge.report(
	self: Bridge,
	id: string,
	status: "built" | "failed",
	message: string,
	path: string?
): (boolean, any)
	return self:_request("POST", `/jobs/{id}/result`, { status = status, message = message, path = path })
end

return Bridge
