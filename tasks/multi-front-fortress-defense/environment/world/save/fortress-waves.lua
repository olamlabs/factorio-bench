local function prune(w)
  for i, members in pairs(w.members) do
    if i < #w.log - 4 then w.members[i] = nil end
  end
end

local function dispatch(w, front, composition, staging)
  local s = game.surfaces[1]
  local n = #w.log + 1
  local nests = s.find_entities_filtered{type = "unit-spawner", force = "enemy", position = front.nest, radius = 40}
  if #nests == 0 then
    w.log[n] = {tick = game.tick, front = front.name, units = 0}
    return
  end
  local group = s.create_unit_group{position = front.nest, force = "enemy"}
  local members = {}
  for _, c in ipairs(composition) do
    for _ = 1, c[2] do
      local nest = nests[#members % #nests + 1]
      local pos = s.find_non_colliding_position(c[1], nest.position, 24, 0.5)
      if pos then
        local unit = s.create_entity{name = c[1], position = pos, force = "enemy"}
        group.add_member(unit)
        members[#members + 1] = unit
      end
    end
  end
  local port = staging and s.find_entities_filtered{force = "player", type = "roboport",
    position = staging, radius = 5, limit = 1}[1]
  if port then
    group.set_command{type = defines.command.attack, target = port, distraction = defines.distraction.by_damage}
    log(string.format("Bot Wall scouts: raid %d aims at a repair port at %.1f, %.1f", n,
      port.position.x, port.position.y))
  else
    group.set_command{type = defines.command.attack_area, destination = staging or front.target, radius = 16,
      distraction = defines.distraction.by_enemy}
  end
  group.start_moving()
  w.log[n] = {tick = game.tick, front = front.name, units = #members}
  w.members[n] = members
  prune(w)
end

local function pressure(w)
  local p = w.pressure
  if not p then return end
  if p.restore and game.tick >= p.restore then
    local restored = 0
    for _, engine in ipairs(p.offline) do
      if engine.valid then
        engine.disabled_by_script = false
        restored = restored + 1
      end
    end
    p.restore, p.offline = nil, nil
    log(string.format("Bot Wall pressure: wall steam restored at tick %d (%d engines)", game.tick, restored))
  end
  if game.tick >= p.trip then
    p.trip = p.trip + 600 * 60
    p.restore = game.tick + 65 * 60
    p.offline = {}
    local generating = 0
    for _, engine in ipairs(storage.fortress.plant.engines) do
      if engine.valid and not engine.disabled_by_script then
        generating = generating + engine.energy_generated_last_tick
        engine.disabled_by_script = true
        if engine.disabled_by_script then p.offline[#p.offline + 1] = engine end
      end
    end
    log(string.format("Bot Wall pressure: wall steam tripped at tick %d (%d engines, %.0f W prior output)",
      game.tick, #p.offline, generating * 60))
  end
  if game.tick >= p.surge then
    p.surge = p.surge + 600 * 60
    local sites = p.repair_approaches
    local composition = sites and {{"big-biter", 7}, {"big-spitter", 9}, {"behemoth-biter", 4}, {"behemoth-spitter", 9}}
      or {{"big-biter", 15}, {"big-spitter", 8}, {"behemoth-biter", 4}, {"behemoth-spitter", 2}}
    local east = #w.log + 1
    dispatch(w, w.fronts[1], composition, sites and sites[1])
    dispatch(w, w.fronts[4], composition, sites and sites[2])
    local south = east + 1
    log(string.format("Bot Wall pressure: east-north and south-west surge at tick %d (raids %d/%d, %d/%d units)",
      game.tick, east, south, w.log[east].units, w.log[south].units))
  end
end

local function update()
  if storage.rehearsal_stopped then return end
  local w = storage.fortress_waves
  if not w or not w.next then return end
  if game.tick >= w.next then
    w.next = w.next + w.interval
    w.rotation = (w.rotation or #w.log) % #w.fronts + 1
    dispatch(w, w.fronts[w.rotation], w.composition)
  end
  pressure(w)
end
remote.add_interface('dst_world', {
  inspect = function()
    return {schema_version = 'v2', rehearsal_stopped = storage.rehearsal_stopped == true}
  end,
  stop_rehearsal = function()
    storage.rehearsal_stopped = true
    return true
  end,
  start_shift = function()
    storage.rehearsal_stopped = false
    return {ok = true}
  end,
})

return {on_nth_tick = {[60] = update}}
