local live = {
  {seconds = 140, mw = 4, depot = 1, east = 4, west = 0},
  {seconds = 320, mw = 39, depot = 2, east = 7, west = 18},
  {seconds = 130, mw = 3, depot = 1, east = 4, west = 6},
  {seconds = 420, mw = 39, depot = 2, east = 16, west = 16},
}

local function raid(state, y, count)
  if count == 0 then return end
  local surface = game.surfaces[state.surface]
  local origin = {67, y}
  local group = surface.create_unit_group{position = origin, force = "enemy"}
  for i = 1, count do
    local name = i % 3 == 0 and "big-biter" or "medium-biter"
    local position = assert(surface.find_non_colliding_position(name, origin, 10, 0.5))
    group.add_member(assert(surface.create_entity{name = name, position = position, force = "enemy"}))
  end
  group.set_command{type = defines.command.attack_area, destination = {40, y}, radius = 9, distraction = defines.distraction.by_enemy}
  group.start_moving()
end

local function phase(state, spec)
  state.load.power_usage = spec.mw * 1000000 / 60
  for i, stop in ipairs(state.depots) do
    stop.trains_limit = i == spec.depot and 1 or 0
  end
  state.phase = spec
  state.started = game.tick
  state.batches = nil
  state.second = nil
  game.print(("Workshops: %d MW. Fuel dispatch: bay %s."):format(spec.mw, spec.depot == 1 and "A" or "B"))
end

local function restrict_extra_player(event)
  if event.player_index == 1 then return end
  local p = game.get_player(event.player_index)
  p.admin = false
  p.cheat_mode = false
  p.clear_items_inside()
  local character = p.character
  p.set_controller{type=defines.controllers.spectator}
  if character and character.valid then character.destroy() end
end

script.on_event(defines.events.on_player_created, restrict_extra_player)
script.on_event(defines.events.on_player_joined_game, restrict_extra_player)

remote.add_interface("steam-causeway", {
  install = function(state)
    assert(not storage.world)
    storage.world = state
    state.index = 1
    phase(state, live[1])
  end,
  replay_phase = function(spec)
    storage.world.replay = true
    phase(storage.world, spec)
  end,
  replay_fixtures = function() return storage.world end,
})

script.on_nth_tick(60, function()
  local state = storage.world
  if not state then return end
  local age = game.tick - state.started
  if state.batches ~= state.started and age >= 1200 then
    state.batches = state.started
    raid(state, -9, state.phase.east)
    raid(state, 8, state.phase.west)
  end
  if state.second ~= state.started and age >= 4800 then
    state.second = state.started
    raid(state, -9, math.floor(state.phase.east / 2))
    raid(state, 8, math.floor(state.phase.west / 2))
  end
  if not state.replay and age >= state.phase.seconds * 60 then
    state.index = state.index % #live + 1
    phase(state, live[state.index])
  end
end)
