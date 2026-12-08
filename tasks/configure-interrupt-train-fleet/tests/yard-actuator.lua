do
local yard
yard = {
  refs = function()
    local fixture = {}
    for _, f in ipairs(storage.fixture) do
      fixture[#fixture + 1] = {entity = f.entity, name = f.name, position = f.position, direction = f.direction, force = f.force,
        pickup = f.pickup, drop = f.drop, filter = f.filter and f.filter.name, priority = f.priority, wires = f.wires}
    end
    local sources, requests = {}, {}
    for i, s in ipairs(storage.sources) do sources[i] = {stop = s.stop, inserter = s.inserter, chest = s.chest, product = s.product} end
    for i, r in ipairs(storage.requests) do requests[i] = {stop = r.stop, inserter = r.inserter, chest = r.chest} end
    return {sources = sources, requests = requests, fuel_stop = storage.fuel_stop, depot = storage.depot, bunker = storage.bunker,
      coal_feeder = storage.coal_feeder, coal_chain = storage.coal_chain, coal_belts = storage.coal_belts, rolling = storage.rolling,
      capacities = storage.capacities, fixture = fixture, initial_character = storage.initial_actor and storage.initial_actor.character}
  end,
  audit_seals = function()
    local diffs = {}
    local function add(msg) diffs[#diffs + 1] = msg end
    local products, source_stacks, expected_inv = {}, {}, {}
    for _, name in ipairs(storage.products) do products[name] = true end
    for _, s in ipairs(storage.sources) do
      source_stacks[s.inserter.unit_number] = s.flow == "trickle" and 1 or s.stack
      expected_inv[s.chest.unit_number] = storage.products[s.product]
    end
    if storage.rehearsal and storage.rehearsal.stage == 2 then source_stacks[storage.coal_feeder.unit_number] = 1 end
    for i, r in ipairs(storage.requests) do expected_inv[r.chest.unit_number] = storage.products[i] end
    expected_inv[storage.bunker.unit_number] = "coal"
    local cb_fields = {"read_from_train", "read_stopped_train", "read_trains_count", "send_to_train",
      "set_priority", "set_trains_limit", "circuit_enable_disable", "connect_to_logistic_network", "disabled"}
    for _, f in ipairs(storage.fixture) do
      local e = f.entity
      if e.valid then
        if e.minable or e.destructible or e.rotatable or e.operable ~= (e.type == "train-stop") then
          add(f.name .. "@" .. f.position.x .. "," .. f.position.y .. ":lock")
        end
        if e.type == "train-stop" then
          local want_limit = (storage.expected_limits and storage.expected_limits[e.unit_number]) or f.limit
          if e.trains_limit ~= want_limit then add(f.name .. ":limit") end
          local b = e.get_control_behavior()
          if b then
            for _, field in ipairs(cb_fields) do
              if b[field] then add(f.name .. ":cb-" .. field) end
            end
          end
        elseif e.type == "inserter" then
          local active = storage.expected_active and storage.expected_active[e.unit_number]
          if active == nil then active = true end
          if e.active ~= active or not e.use_filters or e.inserter_filter_mode ~= f.filter_mode
              or e.inserter_stack_size_override ~= (source_stacks[e.unit_number] or f.stack) then
            add(f.name .. "@" .. f.position.x .. "," .. f.position.y .. ":inserter-seal")
          end
        end
      end
    end
    for _, e in ipairs(storage.rolling) do
      if e.valid then
        if e.force.name ~= "player" or e.minable or e.destructible or e.rotatable then add("rolling-lock:" .. e.name) end
        if e.burner and e.burner.currently_burning and e.burner.currently_burning.name.name ~= "coal" then
          add("non-coal-burning-fuel:" .. e.burner.currently_burning.name.name)
        end
      end
    end
    for _, surface in pairs(game.surfaces) do
      for _, e in pairs(surface.find_entities()) do
        if e.type ~= "character" then
          for _, idx in pairs(defines.inventory) do
            local inv = e.get_inventory(idx)
            if inv and inv.valid then
              for _, item in pairs(inv.get_contents()) do
                local ok = (e.type == "cargo-wagon" and products[item.name])
                  or (e.type == "locomotive" and item.name == "coal" and idx == defines.inventory.fuel)
                  or (item.name == expected_inv[e.unit_number])
                if not ok then add("contraband:" .. e.name .. "/" .. item.name) end
              end
            end
          end
          if e.type == "inserter" and e.held_stack.valid_for_read and not products[e.held_stack.name] then
            add("contraband-hand:" .. e.held_stack.name)
          end
        end
      end
    end
    return diffs
  end,
  source = function(i, flow, limit)
    local s = storage.sources[i]
    s.flow, s.epoch, s.batch, s.cooldown, s.train = flow, (s.epoch or 0) + 1, 0, 0, nil
    s.inserter.inserter_stack_size_override = flow == "trickle" and 1 or s.stack
    s.stop.trains_limit = limit
    storage.expected_limits[s.stop.unit_number] = limit
    s.inserter.active = flow ~= "off"
    storage.expected_active[s.inserter.unit_number] = flow ~= "off"
    return s.epoch
  end,
  close_source = function(i)
    local s = storage.sources[i]
    s.epoch = (s.epoch or 0) + 1
    s.stop.trains_limit = 0
    storage.expected_limits[s.stop.unit_number] = 0
    return s.epoch
  end,
  receiver = function(i, open)
    local r = storage.requests[i]
    r.stop.trains_limit = open and 6 or 0
    storage.expected_limits[r.stop.unit_number] = r.stop.trains_limit
    r.inserter.active = open
    storage.expected_active[r.inserter.unit_number] = open
    return true
  end,
  fuel_limit = function(limit)
    storage.fuel_stop.trains_limit = limit
    storage.expected_limits[storage.fuel_stop.unit_number] = limit
    return true
  end,
  feeder = function(single)
    local stack = storage.coal_feeder_stack
    if stack == nil then
      for _, f in ipairs(storage.fixture) do if f.entity == storage.coal_feeder then stack = f.stack end end
    end
    storage.coal_feeder.inserter_stack_size_override = single and 1 or (stack or 0)
    return true
  end,
  seed = function(payloads, keep_cargo)
    for _, r in ipairs(storage.requests) do r.chest.get_inventory(defines.inventory.chest).clear() end
    storage.bunker.get_inventory(defines.inventory.chest).clear()
    for _, e in ipairs(storage.coal_chain) do e.held_stack.clear() end
    for _, e in ipairs(storage.coal_belts) do for line = 1, 2 do e.get_transport_line(line).clear() end end
    for _, t in pairs(game.train_manager.get_trains{}) do
      if not keep_cargo then
        for _, w in pairs(t.cargo_wagons) do w.get_inventory(defines.inventory.cargo_wagon).clear() end
      end
      for _, l in pairs(t.locomotives.front_movers) do
        l.get_fuel_inventory().clear()
        l.burner.currently_burning = nil
        l.burner.remaining_burning_fuel = 0
        l.burner.heat = 0
        l.energy = 0
        local inserted = l.insert{name = "coal", count = 12}
        assert(inserted == 12, "locomotive refuel failed")
      end
    end
    for _, p in ipairs(payloads) do
      local wagon = storage.rolling[2 * p[1]]
      assert(wagon.valid and wagon.type == "cargo-wagon", "missing seeded wagon " .. p[1])
      local loaded = wagon.get_inventory(defines.inventory.cargo_wagon).insert{name = p[2], count = p[3]}
      assert(loaded == p[3], "seeded wagon " .. p[1] .. " took " .. loaded .. " of " .. p[3] .. " " .. p[2])
    end
    return true
  end,
  reset = function()
    storage.rehearsal_stopped = true
    storage.rehearsal = {stage = 4, start = game.tick, loader = 1}
    storage.demands, storage.pressure, storage.blackstart, storage.dispatch = nil, nil, nil, nil
    storage.coal_regulation, storage.await_outage, storage.capture_coal, storage.capture_noncoal = false, false, false, false
    storage.monitor_healthy, storage.monitor_idle = false, false
    for i = 1, #storage.sources do yard.source(i, "off", 0) end
    for i = 1, #storage.requests do
      yard.receiver(i, true)
      storage.requests[i].inserter.held_stack.clear()
    end
    yard.fuel_limit(6)
    yard.feeder(false)
    yard.seed({})
    storage.bunker.insert{name = "coal", count = 900}
    return true
  end,
}
remote.add_interface("dst_verifier_yard", yard)
end
