local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}
local NO_POWER = defines.entity_status.no_power
local LOW_POWER = defines.entity_status.low_power

local function find(role)
  local r = spec.roles[role]
  local e = game.surfaces[1].find_entity(r[1], {r[2], r[3]})
  local found = assert(e, "missing fixture " .. role)
  return found
end

local function contents(inv)
  local out = {}
  if inv and inv.valid then
    for _, item in pairs(inv.get_contents()) do out[item.name] = (out[item.name] or 0) + item.count end
  end
  return out
end

local function config(e)
  if e.type == "inserter" then
    local filters = {}
    for i = 1, e.filter_slot_count do
      local f = e.get_filter(i)
      filters[i] = f and f.name or ""
    end
    local b = e.get_control_behavior()
    return {use_filters = e.use_filters, filters = filters, mode = e.inserter_filter_mode, stack = e.inserter_stack_size_override,
      cb_enable = b and b.circuit_enable_disable or false, cb_filters = b and b.circuit_set_filters or false,
      cb_stack = b and b.circuit_set_stack_size or false}
  end
  if e.type == "assembling-machine" then
    local recipe = e.get_recipe()
    local b = e.get_control_behavior()
    return {recipe = recipe and recipe.name or "", cb_recipe = b and b.circuit_set_recipe or false}
  end
  if e.type == "container" then return {bar = e.get_inventory(defines.inventory.chest).get_bar()} end
  if e.type == "accumulator" then
    local b = e.get_control_behavior()
    local s = b and b.output_signal
    return {signal = s and s.name or ""}
  end
  return {}
end

local function snapshot()
  local scaffold, others, corpses = {}, {}, {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      local row = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, surface = surface.name, force = e.force.name, quality = e.quality.name}
      if e.type == "character-corpse" then
        corpses[#corpses + 1] = contents(e.get_inventory(defines.inventory.character_corpse))
      elseif e.type == "entity-ghost" then
        row.ghost = e.ghost_name
        others[#others + 1] = row
      elseif e.type ~= "character" then
        if e.minable then
          others[#others + 1] = row
        else
          row.direction, row.operable, row.rotatable, row.destructible = e.direction, e.operable, e.rotatable, e.destructible
          row.wires = dst.wire_facts(e)
          row.cfg = config(e)
          scaffold[#scaffold + 1] = row
        end
      end
    end
  end
  local p = game.players[1]
  local held = {}
  if p then
    for _, id in ipairs({defines.inventory.character_main, defines.inventory.character_trash}) do
      for k, v in pairs(contents(p.get_inventory(id))) do held[k] = (held[k] or 0) + v end
    end
    if p.cursor_stack and p.cursor_stack.valid_for_read then held[p.cursor_stack.name] = (held[p.cursor_stack.name] or 0) + p.cursor_stack.count end
  end
  return {
    scaffold = scaffold,
    others = others,
    held = held,
    corpses = corpses,
    actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions},
    force = p and p.force.name or "",
    physical_surface = p and p.physical_surface.name or "",
    fuel_chest = find("fuel").get_item_count(),
  }
end

local function sample(kind, order_id)
  local belt, hands, machines = 0, 0, 0
  for _, e in ipairs(state.belts) do
    for i = 1, 2 do belt = belt + e.get_transport_line(i).get_item_count() end
  end
  for _, e in ipairs(state.inserters) do
    if e.held_stack.valid_for_read then hands = hands + e.held_stack.count end
  end
  for _, e in ipairs(state.assemblers) do
    for _, id in ipairs({defines.inventory.assembling_machine_input, defines.inventory.assembling_machine_output, defines.inventory.assembling_machine_trash}) do
      local inv = e.get_inventory(id)
      if inv then machines = machines + inv.get_item_count() end
    end
  end
  local made = {}
  for item in pairs(state.stats.input_counts) do
    local d = state.stats.get_input_count(item) - (state.base[item] or 0)
    if d ~= 0 then made[item] = d end
  end
  state.samples[#state.samples + 1] = {
    n = state.n, k = kind, id = order_id, belt = belt, hands = hands, machines = machines,
    chest = contents(state.dispatch.get_inventory(defines.inventory.chest)), made = made,
    fuel = {state.fuel.get_item_count("coal"), state.boiler.burner.inventory.get_item_count("coal"), state.boiler.burner.remaining_burning_fuel},
  }
end

local function begin()
  local fab = remote.interfaces.fab
  assert(fab and fab.configure and fab.service_event, "missing fab.configure/service_event world interface")
  state.handoff = snapshot()
  remote.call("fab", "configure", spec.config)
  script.on_event(remote.call("fab", "service_event"), function(event)
    sample(event.kind, event.order and event.order.id)
  end)
  local surface = game.surfaces[1]
  state.belts = surface.find_entities_filtered{type = "transport-belt"}
  state.inserters = surface.find_entities_filtered{type = "inserter"}
  state.assemblers = {find("gear_assembler"), find("final_assembler")}
  state.loads = {state.assemblers[1], state.assemblers[2], find("radar_1"), find("radar_2"), find("radar_3")}
  state.accs = {find("accumulator_1"), find("accumulator_2"), find("accumulator_3"), find("accumulator_4")}
  state.dispatch, state.fuel, state.boiler = find("dispatch"), find("fuel"), find("boiler")
  state.stats = game.forces.player.get_item_production_statistics(surface)
  state.base = state.stats.input_counts
  state.samples, state.energy, state.power_edges = {}, {}, {}
  state.roll = dst.new_rollup()
end

local function observe(n)
  local energy = 0
  for _, a in ipairs(state.accs) do energy = energy + a.energy end
  state.roll:add(energy)
  local low, no_pow, active = 0, 0, 0
  for i, e in ipairs(state.loads) do
    local bit = 2 ^ (i - 1)
    if e.status == NO_POWER then
      no_pow = no_pow + bit
      low = low + bit
    elseif e.status == LOW_POWER then
      low = low + bit
    end
    if e.active then active = active + bit end
  end
  local last = state.power_edges[#state.power_edges]
  if not last or last[2] ~= low or last[3] ~= active or last[4] ~= no_pow then
    state.power_edges[#state.power_edges + 1] = {n, low, active, no_pow}
  end
  if n % 60 == 0 or n == input.ticks then
    local r = state.roll:flush()
    r.n = n
    state.energy[#state.energy + 1] = r
  end
end

script.on_init(function()
  state.init_tick = game.tick
  begin()
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  observe(n)
  if n % 60 == 0 then sample("tick") end
  if n == input.ticks then
    dst.write_trace(input.world_id, {
      schema = "fab-sushi-trace-v1",
      init_tick = state.init_tick,
      ticks = n,
      handoff = state.handoff,
      final = snapshot(),
      samples = state.samples,
      energy_1hz = state.energy,
      power_edges = state.power_edges,
    }, input.source_sha256)
  end
end)
