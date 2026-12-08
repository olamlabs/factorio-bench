local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local CELL, SPENT = "uranium-fuel-cell", "depleted-uranium-fuel-cell"
local PLANT = {{-93, -30}, {42, 41}}
local SKIP = {["entity-ghost"] = true, ["tile-ghost"] = true, ["item-entity"] = true, character = true, ["character-corpse"] = true}
local state = {n = 0}
local w

local function stock(e, index, item)
  if not e.valid then return 0 end
  return e.get_inventory(index).get_item_count(item)
end

local function held(e)
  if e.valid and e.held_stack.valid_for_read and e.held_stack.name == CELL then return e.held_stack.count end
  return 0
end

local function alive(list)
  local n = 0
  for _, e in pairs(list) do if e.valid then n = n + 1 end end
  return n
end

local function sample()
  local transit = stock(w.wagon, defines.inventory.cargo_wagon, CELL) + held(w.receiver)
  for _, loader in ipairs(w.launchers) do transit = transit + held(loader) end
  local steam, charge = 0, 0
  for _, tank in ipairs(w.tanks) do steam = steam + tank.get_fluid_count("steam") end
  for _, e in ipairs(w.accumulators) do if e.valid then charge = charge + e.energy end end
  return {
    reserves = {stock(w.sources[1], defines.inventory.chest, CELL), stock(w.sources[2], defines.inventory.chest, CELL)},
    transit = transit,
    locker = stock(w.buffer, defines.inventory.chest, CELL),
    queue = stock(w.reactor, defines.inventory.fuel, CELL),
    burned_items = state.items.get_output_count(CELL) - state.base.burned_items,
    remaining = w.reactor.burner.remaining_burning_fuel / state.fuel_value,
    spent = stock(w.spent, defines.inventory.chest, SPENT),
    steam_made = state.fluids.get_input_count("steam") - state.base.steam_made,
    steam = steam,
    charge = charge,
    walls = alive(w.walls),
    lasers = alive(w.lasers),
    kills = state.kills.get_input_count("medium-biter") + state.kills.get_input_count("big-biter") - state.base.kills,
    intrusions = game.surfaces[w.surface].count_entities_filtered{force = "enemy", type = "unit", area = PLANT},
  }
end

local function fixture_rows(list)
  local rows = {}
  for i, e in pairs(list) do
    if e.valid then
      rows[#rows + 1] = {slot = i, name = e.name, x = e.position.x, y = e.position.y, direction = e.direction, surface = e.surface.index,
        force = e.force.name, minable = e.minable, rotatable = e.rotatable, destructible = e.destructible, operable = e.operable}
    end
  end
  return rows
end

local function networks()
  local function ids(list)
    local out = {}
    for _, e in pairs(list) do if e.valid then out[#out + 1] = e.electric_network_id or -1 end end
    return out
  end
  local bays = {}
  for _, e in ipairs(w.fixed) do
    if e.valid and e.name == "small-electric-pole" then bays[#bays + 1] = e end
  end
  return {
    load = w.load.electric_network_id or -1,
    receiver = w.receiver.electric_network_id or -1,
    lasers = ids(w.lasers),
    pumps = ids(game.surfaces[w.surface].find_entities_filtered{name = "pump"}),
    bays = ids(bays),
  }
end

local function holdings()
  local counts = {rail = 0, pump = 0}
  local function add(name, n) if counts[name] then counts[name] = counts[name] + n end end
  for _, p in pairs(game.players) do
    local cursor = p.cursor_stack
    if cursor and cursor.valid_for_read then add(cursor.name, cursor.count) end
    if not (p.character and p.character.valid) then
      for name in pairs(counts) do add(name, p.get_item_count(name)) end
    end
  end
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      if e.type == "item-entity" then
        add(e.stack.name, e.stack.count)
      elseif e.type == "inserter" and e.held_stack.valid_for_read then
        add(e.held_stack.name, e.held_stack.count)
      end
      for i = 1, e.get_max_inventory_index() do
        local inv = e.get_inventory(i)
        if inv then
          for name in pairs(counts) do add(name, inv.get_item_count(name)) end
        end
      end
    end
  end
  return counts
end

local function depot_controls()
  local out = {}
  for i, stop in ipairs(w.depots) do
    local cb = stop.get_control_behavior()
    out[i] = {set_trains_limit = cb ~= nil and cb.set_trains_limit, circuit_enable_disable = cb ~= nil and cb.circuit_enable_disable}
  end
  return out
end

local function construction()
  local fixed = {}
  for _, list in ipairs({w.fixed, w.walls, w.lasers}) do
    for _, e in pairs(list) do if e.valid then fixed[e.unit_number] = true end end
  end
  local rows = {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      local items = e.prototype.items_to_place_this
      if not SKIP[e.type] and not (e.unit_number and fixed[e.unit_number]) and items and #items > 0 then
        rows[#rows + 1] = {name = e.name, type = e.type, item = items[1].name, force = e.force.name, surface = surface.index, x = e.position.x, y = e.position.y}
      end
    end
  end
  return rows
end

local function begin()
  w = assert(remote.call("steam-causeway", "replay_fixtures"), "steam-causeway world state is missing")
  local surface = game.surfaces[w.surface]
  state.items = game.forces.player.get_item_production_statistics(surface)
  state.fluids = game.forces.player.get_fluid_production_statistics(surface)
  state.kills = game.forces.player.get_kill_count_statistics(surface)
  state.fuel_value = prototypes.item[CELL].fuel_value
  state.base = {
    burned_items = state.items.get_output_count(CELL),
    steam_made = state.fluids.get_input_count("steam"),
    kills = state.kills.get_input_count("medium-biter") + state.kills.get_input_count("big-biter"),
  }
  state.facts = {
    actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions},
    fixtures = {fixed = fixture_rows(w.fixed), walls = fixture_rows(w.walls), lasers = fixture_rows(w.lasers)},
    construction = construction(),
    held = holdings(),
    depots = depot_controls(),
    networks = networks(),
    surface = w.surface,
  }
  state.opening = sample()
  state.ends = {}
  local total = 0
  for i, p in ipairs(spec.phases) do
    total = total + p.seconds * 60
    state.ends[total] = i
  end
  state.phase = 1
  state.seconds = {}
end

local function new_second()
  return {req = 0, got = 0, acc_out = 0, acc_in = 0, intrusions_max = 0, locker_max = 0, queue_max = 0, steam_min = nil, limit_min = {}, limit_max = {}}
end

local function record(sec, last_charge)
  local s = sample()
  local usage = w.load.power_usage
  sec.req = sec.req + usage
  sec.got = sec.got + math.min(usage, w.load.energy)
  local delta = s.charge - last_charge
  if delta < 0 then sec.acc_out = sec.acc_out - delta else sec.acc_in = sec.acc_in + delta end
  sec.intrusions_max = math.max(sec.intrusions_max, s.intrusions)
  sec.locker_max = math.max(sec.locker_max, s.locker)
  sec.queue_max = math.max(sec.queue_max, s.queue)
  if sec.steam_min == nil or s.steam < sec.steam_min then sec.steam_min = s.steam end
  for i, stop in ipairs(w.depots) do
    local limit = stop.trains_limit
    sec.limit_min[i] = math.min(sec.limit_min[i] or limit, limit)
    sec.limit_max[i] = math.max(sec.limit_max[i] or limit, limit)
  end
  return s
end

script.on_init(function()
  state.init_tick = game.tick
  begin()
  remote.call("steam-causeway", "replay_phase", spec.phases[1])
  state.sec = new_second()
  state.last = state.opening
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  state.last = record(state.sec, state.last.charge)
  if n % 60 == 0 then
    local sec = state.sec
    sec.p = state.phase
    sec.at = state.last
    state.seconds[#state.seconds + 1] = sec
    state.sec = new_second()
  end
  local ended = state.ends[n]
  if ended and ended < #spec.phases then
    state.phase = ended + 1
    remote.call("steam-causeway", "replay_phase", spec.phases[state.phase])
  end
  if n == input.ticks then
    dst.write_trace(input.world_id, {
      schema = "causeway-trace-v1",
      profile = spec.name,
      init_tick = state.init_tick,
      ticks = n,
      facts = state.facts,
      opening = state.opening,
      rollups_1hz = state.seconds,
      networks_end = networks(),
    }, input.source_sha256)
  end
end)
