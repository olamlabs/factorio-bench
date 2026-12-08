local p = game.players[1]
local controllers = defines.controllers
return helpers.table_to_json({
  player_count = #game.players,
  player = p and {
    index = p.index,
    name = p.name,
    admin = p.admin,
    cheat_mode = p.cheat_mode,
    connected = p.connected,
    controller_ok = p.controller_type == controllers.character or p.controller_type == controllers.ghost,
    permission_group = p.permission_group and p.permission_group.name or nil,
  } or nil,
})
