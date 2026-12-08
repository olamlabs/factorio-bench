require('__base__/script/freeplay/control.lua')
local function restrict_extra_player(event)
  local player = game.get_player(event.player_index)
  if not player then return end
  player.admin = false
  player.cheat_mode = false
  local group = game.permissions.get_group('task-controls')
  if group then group.add_player(player) end
  if storage.actor_index and event.player_index ~= storage.actor_index then
    player.clear_items_inside()
    local character = player.character
    player.set_controller{type = defines.controllers.spectator}
    if character and character.valid then character.destroy() end
    return
  end
end

require('event_handler').add_lib{
  events = {
    [defines.events.on_player_created] = restrict_extra_player,
    [defines.events.on_player_joined_game] = restrict_extra_player,
  },
}

require('mine-shifts')

script.on_nth_tick(60, function()
  if storage.rehearsal_stopped or not storage.mine_service or not storage.mine_shift then return end
  local shift = storage.mine_shift
  if shift.finished then return end
  shift.raids_fired = shift.raids_fired or {}
  local elapsed = math.floor((game.tick - shift.started) / 60)
  local count = ({[240]=48,[420]=44,[600]=48,[720]=48})[elapsed]
  if not count or shift.raids_fired[elapsed] then return end
  shift.raids_fired[elapsed] = true
  local surface = game.surfaces[1]
  for _, site in ipairs(storage.mine_service) do
    local origin = {site.x, -1375}
    local group = surface.create_unit_group{position=origin, force="enemy"}
    for i=1,count do
      local name = i % 2 == 0 and "big-biter" or "medium-biter"
      local pos = surface.find_non_colliding_position(name, {site.x + i%11-5, -1375-i%5}, 16, 0.5)
      if pos then
        local unit = surface.create_entity{name=name, position=pos, force="enemy"}
        if unit then group.add_member(unit) end
      end
    end
    group.set_command{type=defines.command.attack_area, destination={site.x,-1337}, radius=13,
      distraction=defines.distraction.by_enemy}
  end
end)
