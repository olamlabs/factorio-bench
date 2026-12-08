local n = storage.nuclear
if not n then
  return helpers.table_to_json({schema = "nuclear-control-witness-v1", tick = game.tick, storage_missing = true})
end
local function controller_name(value)
  for name, v in pairs(defines.controllers) do
    if v == value then return name end
  end
  return tostring(value)
end
local rules = remote.call("nuclear", "rules")
local players = {}
for _, p in pairs(game.players) do
  local character = p.character
  players[#players + 1] = {
    index = p.index,
    name = p.name,
    connected = p.connected,
    controller = controller_name(p.controller_type),
    physical_controller = controller_name(p.physical_controller_type),
    ticks_to_respawn = p.controller_type == defines.controllers.ghost and p.ticks_to_respawn or nil,
    admin = p.admin,
    cheat_mode = p.cheat_mode,
    force = p.force.name,
    physical_surface = p.physical_surface.index,
    permission_group = p.permission_group and p.permission_group.name or nil,
    character_valid = character ~= nil and character.valid,
    character_force = character and character.valid and character.force.name or nil,
    character_surface = character and character.valid and character.surface.index or nil,
    character_unit = character and character.valid and character.unit_number or nil,
    original_unit = n.character_units[p.index],
  }
end
local corpses = {}
local corpse_budget = {}
for _, corpse in pairs(game.surfaces[1].find_entities_filtered{type = "character-corpse"}) do
  local inv = corpse.get_inventory(defines.inventory.character_corpse)
  for _, stack in pairs(inv and inv.get_contents() or {}) do
    corpses[#corpses + 1] = {name = stack.name, count = stack.count, quality = stack.quality}
    if rules.budget[stack.name] then corpse_budget[stack.name] = (corpse_budget[stack.name] or 0) + stack.count end
  end
end
local audit = remote.call("nuclear", "audit", {ignored_types = {["character-corpse"] = true}, extra_inventory = corpse_budget})
return helpers.table_to_json({
  schema = "nuclear-control-witness-v1",
  tick = game.tick,
  violation = n.violation or false,
  players = players,
  corpses = corpses,
  audit = audit or "valid",
  budget = rules.budget,
  tools = rules.tools,
})
