local p = game.players[1]
local out = {player_count = #game.players}
if p then
  local character = p.character
  out.index = p.index
  out.name = p.name
  out.connected = p.connected
  out.controller = p.controller_type
  out.ordinary = p.controller_type == defines.controllers.character and (not p.connected or (character ~= nil and character.valid))
  out.respawning = p.controller_type == defines.controllers.ghost and character == nil and (p.ticks_to_respawn or 0) > 0
  out.admin = p.admin
  out.cheat_mode = p.cheat_mode
  out.group = p.permission_group and p.permission_group.name or nil
  out.force = p.force.name
  out.surface = p.physical_surface.name
end
return helpers.table_to_json(out)
