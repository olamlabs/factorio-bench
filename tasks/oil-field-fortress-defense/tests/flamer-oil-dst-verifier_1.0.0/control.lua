local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0, rows = {}, shift_edges = {}, approaches = {}, close = {}, presence = {}, open = {}, flames = {}, flame = {}, deaths = {}, groups = {}, boilers = {}, locked_steel_prev = {}, locked_steel_crafts = 0}
local SIG_S = {type = "virtual", name = "signal-S"}

local function surface() return game.surfaces[1] end

local function box_distance(p, e)
  local b = e.bounding_box
  local dx = math.max(b.left_top.x - p.x, 0, p.x - b.right_bottom.x)
  local dy = math.max(b.left_top.y - p.y, 0, p.y - b.right_bottom.y)
  return math.sqrt(dx * dx + dy * dy)
end

local function signal(s)
  if not s then return "" end
  return (s.type or "item") .. ":" .. s.name
end

local function config(e)
  local b = e.get_control_behavior()
  if not b then return "" end
  if e.type == "constant-combinator" then
    local parts = {tostring(#b.sections)}
    for _, section in pairs(b.sections) do
      for _, f in pairs(section.filters) do
        parts[#parts + 1] = signal(f.value) .. "=" .. tostring(f.min)
      end
    end
    return table.concat(parts, "|")
  end
  if e.type == "lamp" or e.type == "furnace" then
    local c = b.circuit_condition or {}
    return table.concat({tostring(b.circuit_enable_disable), signal(c.first_signal), c.comparator or "", signal(c.second_signal), tostring(c.constant)}, "|")
  end
  return ""
end

local function recipe_name(f)
  local rec = f.get_recipe()
  if rec then return rec.name end
  local prev = f.previous_recipe
  if prev then
    if type(prev.name) == "string" then return prev.name end
    if prev.name and prev.name.name then return prev.name.name end
  end
  return ""
end

local function locked_facts()
  local s = surface()
  local out, furnaces = {}, {}
  for _, e in pairs(s.find_entities_filtered{force = "player"}) do
    if not e.minable and not e.destructible then
      local wires = {}
      for _, w in ipairs(dst.wire_facts(e)) do
        if w[1] <= 4 then wires[#wires + 1] = w end
      end
      out[#out + 1] = {name = e.name, x = e.position.x, y = e.position.y, operable = e.operable, wires = wires, config = config(e)}
      if e.name == "electric-furnace" then furnaces[#furnaces + 1] = e end
    end
  end
  return out, furnaces
end

local function update_locked_steel(init_only)
  for _, f in ipairs(state.locked_furnaces or {}) do
    if f.valid then
      local id, finished = f.unit_number, f.products_finished
      local prev = state.locked_steel_prev[id]
      if not init_only and prev ~= nil and finished > prev then
        if recipe_name(f) == "steel-plate" then
          state.locked_steel_crafts = state.locked_steel_crafts + (finished - prev)
        end
      end
      state.locked_steel_prev[id] = finished
    end
  end
end

local function furnace_signals()
  local out = {}
  for i, f in ipairs(state.locked_furnaces or {}) do
    if f.valid then
      out[i] = f.get_signal(SIG_S, defines.wire_connector_id.circuit_red)
        + f.get_signal(SIG_S, defines.wire_connector_id.circuit_green)
    else
      out[i] = false
    end
  end
  return out
end

local function kills()
  local out = {}
  for name, count in pairs(game.forces.player.get_kill_count_statistics(surface()).output_counts) do
    out[name] = {count, prototypes.entity[name].type}
  end
  return out
end

local function boiler_ignitions()
  local now, started = {}, 0
  for _, b in pairs(surface().find_entities_filtered{type = "boiler", force = "player"}) do
    local burner = b.burner
    local fuel = burner and burner.currently_burning
    if fuel and fuel.name.name == "solid-fuel" then
      local left = burner.remaining_burning_fuel
      if left > (state.boilers[b.unit_number] or 0) then started = started + 1 end
      now[b.unit_number] = left
    end
  end
  state.boilers = now
  return started
end

local function counters()
  local s, f = surface(), game.forces.player
  local items, fluids = f.get_item_production_statistics(s), f.get_fluid_production_statistics(s)
  local out = {}
  for i, name in ipairs(spec.items) do out[i] = items.get_input_count(name) end
  out[#out + 1] = fluids.get_input_count("crude-oil")
  return out
end

local function scan_turrets()
  state.turret_list = surface().find_entities_filtered{type = "fluid-turret", force = "player"}
end

local function observe(k)
  local s = surface()
  local units = s.find_entities_filtered{force = "enemy", type = "unit", area = spec.watch_area}
  if #units == 0 then return end
  local near = spec.near_area
  for _, u in pairs(units) do
    local p = u.position
    if p.x >= near[1][1] and p.x <= near[2][1] and p.y >= near[1][2] and p.y <= near[2][2]
      and s.count_entities_filtered{position = p, radius = spec.probe_radius, force = "player", type = spec.production_types, limit = 1} > 0 then
      for _, e in pairs(s.find_entities_filtered{position = p, radius = spec.probe_radius, force = "player", type = spec.production_types}) do
        local d = box_distance(p, e)
        local best = state.close[u.unit_number]
        if not best or d < best[4] then
          state.close[u.unit_number] = {k, u.unit_number, u.name, d, e.name, e.position.x, e.position.y}
        end
      end
    end
  end
  for _, t in pairs(state.turret_list) do
    if t.valid then
      local attack = t.prototype.attack_parameters
      local edge = math.cos(math.pi * attack.turn_range)
      local pos = t.position
      local angle = t.direction * math.pi / 8
      local sin, cos = math.sin(angle), math.cos(angle)
      local engaged = false
      for _, enemy in pairs(s.find_entities_filtered{force = "enemy", type = "unit", position = pos, radius = attack.range}) do
        local dx, dy = enemy.position.x - pos.x, enemy.position.y - pos.y
        local distance = math.sqrt(dx * dx + dy * dy)
        if distance >= attack.min_range and dx * sin - dy * cos >= edge * distance then
          engaged = true
          break
        end
      end
      local target = t.shooting_target
      local firing = target ~= nil and target.valid and target.force.name == "enemy"
      if engaged or firing then
        local a = state.flame[t.unit_number]
        if not a then
          a = {k, t.unit_number, 0, 0, 0, 0, 0}
          state.flame[t.unit_number] = a
        end
        if engaged then
          local working = t.status == defines.entity_status.working
          local fueled = t.get_fluid_count() > 0
          a[3] = a[3] + 1
          if working and fueled then a[4] = a[4] + 1 end
          if working then a[5] = a[5] + 1 end
          if fueled then a[6] = a[6] + 1 end
        end
        if firing then a[7] = a[7] + 1 end
      end
    end
  end
end

local function sample(k)
  local s = surface()
  local near = s.find_entities_filtered{force = "enemy", type = "unit", area = spec.near_area}
  local present = {}
  for _, u in pairs(near) do
    local id = u.unit_number
    present[id] = true
    local run = state.open[id]
    if run then
      run[3] = k
    else
      run = {id, k, k}
      state.open[id] = run
      state.presence[#state.presence + 1] = run
    end
  end
  for id in pairs(state.open) do
    if not present[id] then state.open[id] = nil end
  end
  for _, row in pairs(state.close) do state.approaches[#state.approaches + 1] = row end
  state.close = {}
  for _, row in pairs(state.flame) do state.flames[#state.flames + 1] = row end
  state.flame = {}
  local clock = state.clock
  local shift = clock ~= nil and clock.valid and clock.get_control_behavior().enabled or false
  local prev_shift = state.prev_shift == nil and shift or state.prev_shift
  state.rows[#state.rows + 1] = {
    k = k,
    c = counters(),
    ignitions = boiler_ignitions(),
    near = #near,
    shift = shift,
    prev_shift = prev_shift,
    furnace_s = furnace_signals(),
    locked_steel = state.locked_steel_crafts,
  }
  scan_turrets()
end

local function begin()
  local s = surface()
  local waves = remote.interfaces.fortress_waves
  assert(waves and waves.hold, "world lacks remote interface fortress_waves.hold")
  remote.call("fortress_waves", "hold", spec.profile)
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  state.locked, state.locked_furnaces = locked_facts()
  update_locked_steel(true)
  for _, e in pairs(s.find_entities_filtered{type = "constant-combinator", force = "player"}) do
    if not e.minable and not e.destructible then state.clock = e end
  end
  state.kills_start = kills()
  state.ticks_per_day = s.ticks_per_day
  state.first_tick = game.tick
  scan_turrets()
  observe(0)
  sample(0)
end

local function finish()
  for _, row in pairs(state.close) do state.approaches[#state.approaches + 1] = row end
  dst.write_trace(input.world_id, {
    schema = "flamer-oil-trace-v2",
    profile = spec.profile,
    init_tick = state.init_tick,
    first_tick = state.first_tick,
    ticks = state.n,
    ticks_per_day = state.ticks_per_day,
    actor = state.actor,
    locked = state.locked,
    shift_edges = state.shift_edges,
    rows_1hz = state.rows,
    approaches = state.approaches,
    presence = state.presence,
    flames = state.flames,
    deaths = state.deaths,
    groups = state.groups,
    kills_start = state.kills_start,
    kills_end = kills(),
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  local u = n - 1
  if u == 0 then
    begin()
  else
    update_locked_steel(false)
    observe(math.ceil(u / 60))
    if u % 60 == 0 then
      sample(u / 60)
    elseif state.clock and state.clock.valid then
      local cur = state.clock.get_control_behavior().enabled
      if state.prev_shift ~= nil and cur ~= state.prev_shift then
        state.shift_edges[#state.shift_edges + 1] = {
          n = n,
          shift = cur,
          prev_shift = state.prev_shift,
          furnace_s = furnace_signals(),
        }
      end
    end
  end
  if state.clock and state.clock.valid then
    state.prev_shift = state.clock.get_control_behavior().enabled
  end
  if n == input.ticks then finish() end
end)

script.on_event(defines.events.on_entity_died, function(event)
  local e = event.entity
  if e.force.name == "player" then
    state.deaths[#state.deaths + 1] = {state.n, e.name, e.type, e.position.x, e.position.y}
  end
end)

script.on_event(defines.events.on_unit_group_created, function(event)
  local g = event.group
  state.groups[#state.groups + 1] = {state.n, g.position.x, g.position.y}
end)
