local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}

local function find(role)
  local r = spec.roles[role]
  local e = game.surfaces[1].find_entity(r[1], {r[2], r[3]})
  local found = assert(e, "missing fixture " .. role)
  return found
end

local function signal(s)
  if not s then return nil end
  return (s.type or "item") .. ":" .. s.name
end

local function condition(c)
  if not c then return nil end
  return {first = signal(c.first_signal), second = signal(c.second_signal), comparator = c.comparator, constant = c.constant}
end

local function config(e)
  local row = {}
  local t = e.type
  if t == "underground-belt" then row.underground_type = e.belt_to_ground_type end
  local modules = e.get_module_inventory()
  if modules then row.modules = modules.get_item_count() end
  if t == "assembling-machine" then
    local recipe = e.get_recipe()
    row.recipe = recipe and recipe.name or ""
  elseif t == "inserter" then
    row.stack_override = e.inserter_stack_size_override
    row.filter_mode = e.inserter_filter_mode
    row.use_filters = e.use_filters
    row.filters = {}
    for i = 1, e.filter_slot_count do
      local f = e.get_filter(i)
      row.filters[i] = f and f.name or ""
    end
    local cb = e.get_control_behavior()
    if cb then
      row.cb = {enabled = cb.circuit_enable_disable, condition = condition(cb.circuit_condition),
        logistic = cb.connect_to_logistic_network, set_filters = cb.circuit_set_filters,
        set_stack = cb.circuit_set_stack_size, read_hand = cb.circuit_read_hand_contents}
    end
  elseif t == "splitter" then
    row.input_priority = e.splitter_input_priority
    row.output_priority = e.splitter_output_priority
    row.filter = e.splitter_filter and e.splitter_filter.name or ""
  elseif t == "container" then
    row.bar = e.get_inventory(defines.inventory.chest).get_bar()
  elseif t == "pump" then
    local cb = e.get_control_behavior()
    if cb then row.cb = {enabled = cb.circuit_enable_disable, condition = condition(cb.circuit_condition)} end
  elseif t == "accumulator" then
    local cb = e.get_control_behavior()
    row.output_signal = cb and signal(cb.output_signal) or ""
  elseif t == "decider-combinator" then
    row.parameters = e.get_control_behavior().parameters
  elseif t == "constant-combinator" then
    local cb = e.get_control_behavior()
    row.enabled = cb.enabled
    row.sections = {}
    for i = 1, cb.sections_count do
      local s = cb.get_section(i)
      row.sections[i] = {active = s.active, group = s.group, multiplier = s.multiplier, filters = s.filters}
    end
  elseif t == "power-switch" then
    local cb = e.get_control_behavior()
    if cb then row.cb = {enabled = cb.circuit_enable_disable, condition = condition(cb.circuit_condition)} end
  end
  return row
end

local function audit()
  local entities, plant = {}, {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities_filtered{force = "player"}) do
      if e.type ~= "character" then
        local row = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, surface = surface.name,
          quality = e.quality.name, direction = e.direction, active = e.active,
          minable = e.minable, destructible = e.destructible, wires = dst.wire_facts(e)}
        for k, v in pairs(config(e)) do row[k] = v end
        entities[#entities + 1] = row
        if not e.minable then plant[#plant + 1] = e end
      end
    end
  end
  local supplies, units = {}, {}
  for i, s in ipairs(spec.supplies) do
    local chest = game.surfaces[1].find_entity("steel-chest", {s[1], s[2]})
    local contents = {}
    if chest then
      units[chest.unit_number] = true
      for _, item in pairs(chest.get_inventory(defines.inventory.chest).get_contents()) do
        contents[#contents + 1] = {item.name, item.quality, item.count}
      end
    end
    supplies[i] = {x = s[1], y = s[2], found = chest ~= nil, contents = contents}
  end
  return entities, plant, supplies, units
end

local function extra_coal()
  local total = 0
  for _, p in pairs(game.players) do
    for _, id in ipairs({defines.inventory.character_main, defines.inventory.character_trash}) do
      local inv = p.get_inventory(id)
      if inv and inv.valid then total = total + inv.get_item_count("coal") end
    end
    if p.cursor_stack and p.cursor_stack.valid_for_read and p.cursor_stack.name == "coal" then
      total = total + p.cursor_stack.count
    end
  end
  for _, surface in pairs(game.surfaces) do
    for _, corpse in pairs(surface.find_entities_filtered{type = "character-corpse"}) do
      local inv = corpse.get_inventory(defines.inventory.character_corpse)
      if inv and inv.valid then total = total + inv.get_item_count("coal") end
    end
    for _, drop in pairs(surface.find_entities_filtered{type = "item-entity"}) do
      if drop.stack and drop.stack.valid_for_read and drop.stack.name == "coal" then
        total = total + drop.stack.count
      end
    end
  end
  return total
end

local function commission(plant, supply_units)
  local stats = game.forces.player.get_item_production_statistics(game.surfaces[1])
  local coal_mined = stats.get_input_count("coal")
  local iron_ore_mined = stats.get_input_count("iron-ore")
  local copper_ore_mined = stats.get_input_count("copper-ore")
  local coal_burned_before = stats.get_output_count("coal")
  local carried_coal = extra_coal()
  local bunker, receiving_chest, water = find("coal"), find("coal_feed"), find("water")
  local saved_water = water.fluidbox[1]
  local coal = bunker.get_item_count("coal")
  local receiving_before = receiving_chest.get_item_count("coal")
  local kept = math.min(coal, spec.bunker_stock)
  local returned = 0
  bunker.clear_items_inside()
  if kept > 0 then bunker.insert{name = "coal", count = kept} end
  local receiving = receiving_before + coal - kept
  for _, e in ipairs(plant) do
    local t = e.type
    if t == "container" then
      if not supply_units[e.unit_number] then e.clear_items_inside() end
    elseif t == "assembling-machine" or t == "boiler" or t == "furnace" then
      if e.burner then
        local unburnt = e.burner.inventory.get_item_count("coal")
        receiving = receiving + unburnt
        returned = returned + unburnt
      end
      e.clear_items_inside()
      if e.burner then
        e.burner.remaining_burning_fuel = 0
        e.burner.heat = 0
      end
    elseif t == "inserter" then
      e.held_stack.clear()
    elseif t == "transport-belt" or t == "underground-belt" or t == "splitter" then
      for i = 1, e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
    end
    if e ~= water and #e.fluidbox > 0 then e.clear_fluid_inside() end
  end
  receiving_chest.clear_items_inside()
  local stocked = math.min(receiving, spec.bunker_stock + spec.receiving_stock - kept)
  if stocked > 0 then receiving_chest.insert{name = "coal", count = stocked} end
  water.fluidbox[1] = saved_water
  return {bunker_before = coal, receiving_before = receiving_before, bunker_kept = kept, burner_returned = returned,
    receiving_offered = receiving, receiving_stocked = stocked, coal_mined = coal_mined,
    iron_ore_mined = iron_ore_mined, copper_ore_mined = copper_ore_mined,
    coal_burned_before = coal_burned_before, extra_coal = carried_coal,
    water = saved_water and saved_water.amount or 0,
    priming = find("fuel_transfer").burner.inventory.get_item_count("coal")}
end

local function drive(e)
  local phase = math.floor(e / spec.shift_ticks) % 3
  local supplying = phase ~= 2 or e % spec.shift_ticks >= spec.dip_ticks
  game.surfaces[1].daytime = phase == 1 and 0.5 or 0
  state.iron_feeder.active = supplying
  state.copper_feeder.active = supplying
end

local function charge()
  return state.accumulator.energy / spec.accumulator_joules * 100
end

local function region(q)
  if q <= spec.charge_low then return 0 end
  if q >= spec.charge_high then return 2 end
  return 1
end

local function new_second()
  return {engine = 0, connected = 0}
end

local function sample(e)
  local crafts, stocks = {}, {}
  for i, role in ipairs(spec.crafters) do crafts[i] = find(role).products_finished end
  for i, s in ipairs(spec.stocks) do
    local total = 0
    for _, role in ipairs(s[1]) do total = total + find(role).get_item_count(s[2]) end
    stocks[i] = total
  end
  local sec = state.sec
  state.samples[#state.samples + 1] = {e = e, crafts = crafts, stocks = stocks, engine = sec.engine,
    cmin = sec.cmin, cmax = sec.cmax, connected = sec.connected}
  state.sec = new_second()
end

local function begin()
  dst.stop_rehearsal(true)
  state.inspect = dst.world_inspect(true)
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  local entities, plant, supplies, units = audit()
  state.entities, state.supplies = entities, supplies
  state.commissioning = commission(plant, units)
  state.iron_feeder, state.copper_feeder = find("primary_iron"), find("primary_copper")
  state.accumulator, state.switch, state.engine = find("accumulator"), find("power_switch"), find("engine")
  state.commission_tick = game.tick
  state.samples, state.edges, state.sec = {}, {}, new_second()
end

local function account()
  local sec = state.sec
  local q = charge()
  sec.engine = sec.engine + state.engine.energy_generated_last_tick
  if sec.cmin == nil or q < sec.cmin then sec.cmin = q end
  if sec.cmax == nil or q > sec.cmax then sec.cmax = q end
  if state.switch.power_switch_state then sec.connected = sec.connected + 1 end
end

local function step(e)
  drive(e)
  local q = charge()
  local connected = state.switch.power_switch_state
  local r = region(q)
  if r ~= state.region or connected ~= state.connected then
    state.edges[#state.edges + 1] = {e, r, connected, q}
    state.region, state.connected = r, connected
  end
  if e % 60 == 0 then sample(e) end
end

local function finish(e)
  local ghosts = 0
  for _, surface in pairs(game.surfaces) do
    ghosts = ghosts + surface.count_entities_filtered{type = {"entity-ghost", "tile-ghost"}}
  end
  dst.write_trace(input.world_id, {
    schema = "factory-repair-trace-v2",
    init_tick = state.init_tick,
    commission_tick = state.commission_tick,
    ticks = e,
    inspect = state.inspect,
    actor = state.actor,
    entities = state.entities,
    supplies = state.supplies,
    commissioning = state.commissioning,
    samples = state.samples,
    edges = state.edges,
    ghosts = ghosts,
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  local e = n - 1
  if n == 1 then begin() else account() end
  step(e)
  if e == spec.graded_ticks then finish(e) end
end)
