local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}
local CRAFTER = {"crafter_input", "crafter_output", "crafter_trash", "assembling_machine_dump"}
local BELTS = {["transport-belt"] = true, ["underground-belt"] = true, splitter = true}

local function find(role)
  return game.surfaces[1].find_entity(role[1], {role[2], role[3]})
end

local function config(e)
  if e.type == "inserter" then
    local b = e.get_control_behavior()
    local c = b and b.circuit_condition
    local s = c and c.first_signal
    return table.concat({tostring(b and b.circuit_enable_disable), s and s.name or "", c and c.comparator or "", tostring(c and c.constant), tostring(e.inserter_stack_size_override), tostring(e.use_filters)}, "|")
  end
  if e.type == "constant-combinator" then
    local out = {}
    for _, section in pairs(e.get_control_behavior().sections) do
      for _, slot in pairs(section.filters) do
        out[#out + 1] = (slot.value and slot.value.name or "") .. ":" .. tostring(slot.min)
      end
    end
    return table.concat(out, ",")
  end
  if e.type == "container" then
    return "bar=" .. e.get_inventory(defines.inventory.chest).get_bar()
  end
  return ""
end

local function facts()
  local sealed, others = {}, {}
  for _, e in pairs(game.surfaces[1].find_entities()) do
    if e.type ~= "character" and e.type ~= "character-corpse" then
      local row = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, force = e.force.name}
      if not e.minable and not e.destructible then
        row.wires = dst.wire_facts(e)
        row.config = config(e)
        sealed[#sealed + 1] = row
      else
        local box = e.bounding_box
        row.box = {box.left_top.x, box.left_top.y, box.right_bottom.x, box.right_bottom.y}
        others[#others + 1] = row
      end
    end
  end
  return sealed, others
end

local function resolve()
  local missing = {}
  local function get(role, label)
    local e = find(role)
    if not e then missing[#missing + 1] = label end
    return e
  end
  local function list(roles, label)
    local out = {}
    for i, role in ipairs(roles) do out[i] = get(role, label .. "[" .. i .. "]") end
    return out
  end
  local r = spec.roles
  state.banks = {}
  for key, role in pairs(r.banks) do state.banks[key] = get(role, "bank." .. key) end
  state.radars = list(r.radars, "radar")
  state.accumulators = list(r.accumulators, "accumulator")
  state.collectors = list(r.collectors, "collector")
  state.sinks = list(r.sinks, "sink")
  state.bulks = list(r.bulks, "bulk")
  state.boiler = get(r.boiler, "boiler")
  state.engines = list(r.engines, "engine")
  state.pipes = list(r.pipes, "pipe")
  state.coal = get(r.coal, "coal")
  state.burner = get(r.burner, "burner")
  state.inputs = {}
  for i, input_role in ipairs(r.inputs) do
    state.inputs[i] = {dock = get(input_role.dock, "dock[" .. i .. "]"), feeder = get(input_role.feeder, "feeder[" .. i .. "]"), item = input_role.item}
  end
  return missing
end

local function shock_at(elapsed)
  local shock = {radars = 0}
  for _, seg in ipairs(spec.profile.segments) do
    if elapsed >= seg.from and elapsed < seg.to then
      for key, value in pairs(seg.shock) do shock[key] = value end
    end
  end
  return shock
end

local function apply(shock)
  for _, half in ipairs({"north", "south"}) do
    state.banks["copper_" .. half].get_or_create_control_behavior().enabled = shock.copper ~= half
    state.banks["iron_" .. half].get_or_create_control_behavior().enabled = shock.iron ~= half
  end
  for _, half in ipairs({"upper", "lower"}) do
    state.banks["drain_" .. half].get_or_create_control_behavior().enabled = shock.sink ~= half
  end
  for i, radar in ipairs(state.radars) do radar.active = i <= shock.radars end
end

local function cold_start()
  local s = game.surfaces[1]
  local plot = spec.plot
  for _, item in ipairs(s.find_entities_filtered{area = {{plot[1] - 5, plot[2] - 5}, {plot[3] + 5, plot[4] + 5}}, type = "item-entity"}) do item.destroy() end
  for _, e in ipairs(s.find_entities_filtered{area = {{plot[1], plot[2]}, {plot[3], plot[4]}}, force = "player"}) do
    if e.type == "assembling-machine" then
      local recipe = e.get_recipe()
      if recipe then e.set_recipe(nil) e.set_recipe(recipe.name) end
      for _, name in ipairs(CRAFTER) do
        local inventory = e.get_inventory(defines.inventory[name])
        if inventory then inventory.clear() end
      end
    elseif e.type == "inserter" then
      if e.held_stack.valid_for_read then e.held_stack.clear() end
    elseif BELTS[e.type] then
      for i = 1, e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
    elseif e.type == "container" then
      e.get_inventory(defines.inventory.chest).clear()
    end
  end
  for _, bulk in ipairs(state.bulks) do
    if bulk.held_stack.valid_for_read then bulk.held_stack.clear() end
  end
  for _, input_fixture in ipairs(state.inputs) do
    input_fixture.dock.get_inventory(defines.inventory.chest).clear()
    local feeder = input_fixture.feeder.get_inventory(defines.inventory.chest)
    feeder.clear()
    feeder.insert{name = input_fixture.item, count = spec.plates}
  end
  for _, chest in ipairs(state.sinks) do chest.get_inventory(defines.inventory.chest).clear() end
  for _, chest in ipairs(state.collectors) do chest.get_inventory(defines.inventory.chest).clear() end
  local boiler = state.boiler
  boiler.burner.inventory.clear()
  boiler.burner.remaining_burning_fuel = 0
  for i = 1, #boiler.fluidbox do boiler.fluidbox[i] = nil end
  for _, e in ipairs(state.engines) do e.fluidbox[1] = nil end
  for _, e in ipairs(state.pipes) do e.fluidbox[1] = nil end
  local burner = state.burner
  burner.burner.inventory.clear()
  burner.burner.remaining_burning_fuel = 0
  burner.burner.inventory.insert{name = "coal", count = 2}
  for _, a in ipairs(state.accumulators) do a.energy = spec.accumulator_energy end
  local coal = state.coal.get_inventory(defines.inventory.chest)
  coal.clear()
  coal.insert{name = "coal", count = spec.coal}
  apply({radars = 0})
end

local function produced()
  return game.forces.player.get_item_production_statistics(game.surfaces[1]).get_input_count("electronic-circuit")
end

local function delivered()
  local count = 0
  for _, chest in ipairs(state.collectors) do count = count + chest.get_inventory(defines.inventory.chest).get_item_count("electronic-circuit") end
  return count
end

local function new_second()
  return {emin = nil, short = 0}
end

local function flush()
  local sec = state.sec
  sec.d = delivered()
  sec.made = produced() - state.made0
  state.seconds[#state.seconds + 1] = sec
  state.sec = new_second()
end

local function write(extra)
  local payload = {
    schema = "kit-factory-trace-v1",
    init_tick = state.init_tick,
    profile = spec.profile.id,
    inspect = state.inspect,
    actor = state.actor,
    sealed = state.sealed,
    others = state.others,
    missing = state.missing,
    seconds = state.seconds,
  }
  for k, v in pairs(extra or {}) do payload[k] = v end
  dst.write_trace(input.world_id, payload, input.source_sha256)
end

local function begin()
  dst.stop_rehearsal(true)
  state.inspect = dst.world_inspect(true)
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = "Default", denied_actions = spec.denied_actions}
  state.sealed, state.others = facts()
  state.missing = resolve()
  state.seconds = {}
  if #state.missing > 0 then return false end
  cold_start()
  state.made0 = produced()
  state.sec = new_second()
  return true
end

local function step(n)
  local elapsed = n - 1
  local boundary = elapsed % 60 == 0
  if boundary then
    if elapsed > 0 then flush() end
    apply(shock_at(elapsed))
  end
  local sec = state.sec
  local energy = 0
  for _, a in ipairs(state.accumulators) do energy = energy + a.energy end
  if sec.emin == nil or energy < sec.emin then sec.emin = energy end
  if not boundary then
    for _, radar in ipairs(state.radars) do
      if radar.active and radar.status ~= defines.entity_status.working then sec.short = sec.short + 1 end
    end
  end
  if n == input.ticks then
    flush()
    write()
  end
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 and not begin() then
    write()
    state.done = true
  end
  if state.done then return end
  step(n)
end)
