local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0, samples = {}, deaths = {}}

local function counters()
  local stats = game.forces.player.get_item_production_statistics(game.surfaces[1])
  local out = {}
  for i, row in ipairs(spec.counters) do
    if row[1] == "produced" then
      out[i] = stats.get_input_count(row[2])
    else
      out[i] = stats.get_output_count(row[2])
    end
  end
  return out
end

local function locked_kit()
  local entities, modules = {}, {}
  for _, name in ipairs(spec.locked_entities) do entities[name] = 0 end
  for _, surface in pairs(game.surfaces) do
    for _, name in ipairs(spec.locked_entities) do
      entities[name] = entities[name] + surface.count_entities_filtered{name = name}
    end
    for _, e in pairs(surface.find_entities_filtered{type = spec.module_hosts}) do
      local inventory = e.get_module_inventory()
      if inventory then
        for _, item in pairs(inventory.get_contents()) do
          modules[item.name] = (modules[item.name] or 0) + item.count
        end
      end
    end
  end
  return {tick = game.tick, entities = entities, modules = modules}
end

local function add_fuel(out, inv, names)
  if not inv or not inv.valid then return end
  for _, name in ipairs(names) do
    local n = inv.get_item_count(name)
    if n > 0 then out[name] = (out[name] or 0) + n end
  end
end

local function preloaded_fuel()
  local names = spec.high_energy_fuels or {}
  local out = {}
  for _, name in ipairs(names) do out[name] = 0 end
  local BELTS = {["transport-belt"] = true, ["underground-belt"] = true, splitter = true}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      if e.burner and e.burner.inventory then add_fuel(out, e.burner.inventory, names) end
      if e.type == "container" or e.type == "logistic-container" then
        add_fuel(out, e.get_inventory(defines.inventory.chest), names)
      elseif e.type == "cargo-wagon" then
        add_fuel(out, e.get_inventory(defines.inventory.cargo_wagon), names)
      elseif e.type == "car" or e.type == "spider-vehicle" then
        add_fuel(out, e.get_inventory(defines.inventory.car_trunk), names)
      elseif e.type == "character-corpse" then
        add_fuel(out, e.get_inventory(defines.inventory.character_corpse), names)
      elseif BELTS[e.type] then
        for line = 1, e.get_max_transport_line_index() do
          local tl = e.get_transport_line(line)
          for _, name in ipairs(names) do
            local n = tl.get_item_count(name)
            if n > 0 then out[name] = out[name] + n end
          end
        end
      elseif e.type == "inserter" and e.held_stack and e.held_stack.valid_for_read then
        for _, name in ipairs(names) do
          if e.held_stack.name == name then out[name] = out[name] + e.held_stack.count end
        end
      elseif e.type == "item-entity" and e.stack and e.stack.valid_for_read then
        for _, name in ipairs(names) do
          if e.stack.name == name then out[name] = out[name] + e.stack.count end
        end
      end
    end
  end
  for _, p in pairs(game.players) do
    add_fuel(out, p.get_inventory(defines.inventory.character_main), names)
    add_fuel(out, p.get_inventory(defines.inventory.character_trash), names)
    if p.cursor_stack and p.cursor_stack.valid_for_read then
      for _, name in ipairs(names) do
        if p.cursor_stack.name == name then out[name] = out[name] + p.cursor_stack.count end
      end
    end
  end
  return out
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_entity_died, function(event)
  local e = event.entity
  if e.force.name == "player" then
    state.deaths[#state.deaths + 1] = {state.n - 1, e.name}
  end
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then
    dst.stop_rehearsal(false)
    state.actor = dst.actor_audit{
      expected_seats = 1,
      permission_group = spec.permission_group,
      denied_actions = spec.denied_actions,
    }
    state.kit_start = locked_kit()
    state.high_energy_fuel_start = preloaded_fuel()
    state.engineers_left = 0
    for _, player in pairs(game.players) do
      local character = player.character
      if character then
        player.set_controller{type = defines.controllers.spectator}
        character.destroy()
        state.engineers_left = state.engineers_left + 1
      end
    end
    for _, surface in pairs(game.surfaces) do
      for _, e in pairs(surface.find_entities_filtered{force = "player", type = {"character", "construction-robot"}}) do
        if e.valid then e.destroy() end
      end
    end
  end
  if (n - 1) % spec.sample_ticks == 0 then
    state.samples[#state.samples + 1] = {n - 1, counters()}
  end
  if n == input.ticks then
    dst.write_trace(input.world_id, {
      schema = "smoke-ration-trace-v1",
      init_tick = state.init_tick,
      first_tick = game.tick - n + 1,
      counters = spec.counters,
      samples = state.samples,
      actor = state.actor,
      engineers_left = state.engineers_left,
      kit_start = state.kit_start,
      kit_end = locked_kit(),
      high_energy_fuel_start = state.high_energy_fuel_start,
      deaths = state.deaths,
    }, input.source_sha256)
  end
end)
