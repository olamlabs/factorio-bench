local players = {}
for _, p in pairs(game.players) do
  players[#players + 1] = {index = p.index, name = p.name, admin = p.admin, cheat_mode = p.cheat_mode, connected = p.connected,
    controller = p.controller_type, physical_controller = p.physical_controller_type,
    character = p.character ~= nil, ticks_to_respawn = p.ticks_to_respawn or 0,
    permission_group = p.permission_group and p.permission_group.name or "",
    force = p.force.name, surface = p.physical_surface.index}
end
local inspect = remote.interfaces.dst_world and remote.call("dst_world", "inspect") or nil
return helpers.table_to_json({players = players, inspect = inspect})
