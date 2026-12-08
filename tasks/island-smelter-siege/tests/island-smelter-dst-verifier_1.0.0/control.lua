local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local S = {n = 0}
local RAW = spec.raw_items
local SKIP = {}
for _, t in ipairs(spec.ignored_types) do SKIP[t] = true end

local function at(role)
  local r = spec.roles[role]
  return game.surfaces[1].find_entity(r[1], {r[2], r[3]})
end

local function sig(s)
  if not s then return "" end
  return (s.type or "item") .. ":" .. s.name
end

local function control(e)
  local ok, b = pcall(function() return e.get_control_behavior() end)
  if not ok or not b then return "" end
  local parts = {}
  for _, key in ipairs({"circuit_enable_disable", "circuit_read_hand_contents", "circuit_set_filters", "read_contents",
                         "circuit_set_recipe", "circuit_read_contents", "circuit_read_working", "circuit_set_stack_size",
                         "set_filter", "set_priority_list", "set_ignore_unlisted_targets"}) do
    local got, v = pcall(function() return b[key] end)
    if got and v ~= nil then parts[#parts + 1] = key .. "=" .. tostring(v) end
  end
  local got, c = pcall(function() return b.circuit_condition end)
  if got and c then
    parts[#parts + 1] = "condition=" .. sig(c.first_signal) .. (c.comparator or "") .. sig(c.second_signal) .. tostring(c.constant)
  end
  return table.concat(parts, "|")
end

local function row(e)
  local r = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, force = e.force.name, quality = e.quality.name}
  if e.minable then return r end
  r.direction = e.direction
  r.operable = e.operable
  r.destructible = e.destructible
  r.rotatable = e.rotatable
  r.deconstruct = e.to_be_deconstructed()
  r.cb = control(e)
  r.wires = dst.wire_facts(e)
  if e.type == "assembling-machine" then
    local recipe = e.get_recipe()
    r.recipe = recipe and recipe.name or ""
  end
  if e.type == "container" or e.type == "logistic-container" then
    r.bar = e.get_inventory(defines.inventory.chest).get_bar()
  end
  return r
end

local function contents(e)
  local out = {}
  if e and e.valid then
    for _, item in pairs(e.get_inventory(defines.inventory.chest).get_contents()) do
      out[item.name] = (out[item.name] or 0) + item.count
    end
  end
  return out
end

local function census()
  local scaffold, others, counts, ghosts = {}, {}, {}, 0
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      counts[e.name] = (counts[e.name] or 0) + 1
      if e.type == "entity-ghost" or e.type == "tile-ghost" then ghosts = ghosts + 1 end
      if not SKIP[e.type] and (e.force.name == "player" or e.force.name == "enemy") then
        local r = row(e)
        r.surface = surface.name
        if e.minable then others[#others + 1] = r else scaffold[#scaffold + 1] = r end
      end
    end
  end
  local nonfinite = {}
  for _, name in ipairs(spec.nonfinite) do nonfinite[name] = counts[name] or 0 end
  return scaffold, others, nonfinite, ghosts
end

local function apply(index, n)
  local prof = spec.phases[index]
  S.profile, S.profile_tick = prof, n
  if S.customer and S.customer.valid then S.customer.power_usage = prof.load / 60 end
  for _, d in pairs(S.docks) do
    if d.consumer and d.consumer.valid then d.first = d.consumer.products_finished end
  end
end

local function raw_in_process()
  local n = 0
  for _, line in ipairs(S.lines) do
    if line.valid and #line > 0 then
      for _, item in ipairs(RAW) do n = n + line.get_item_count(item) end
    end
  end
  for _, e in ipairs(S.inserters) do
    if e.valid then
      local stack = e.held_stack
      if stack.valid_for_read and S.raw[stack.name] then n = n + stack.count end
    end
  end
  for _, inv in ipairs(S.inventories) do
    if inv.valid then
      for _, item in ipairs(RAW) do n = n + inv.get_item_count(item) end
    end
  end
  return n
end

local function raw_on_ground()
  local n = 0
  for _, e in pairs(game.surfaces[1].find_entities_filtered{type = "item-entity"}) do
    if S.raw[e.stack.name] then n = n + e.stack.count end
  end
  return n
end

local function sum_crafts(list)
  local n = 0
  for _, e in ipairs(list) do if e and e.valid then n = n + e.products_finished end end
  return n
end

local function cracks_finished()
  local c = S.cracker
  return c and c.valid and c.products_finished or 0
end

local function cracks_started()
  local c = S.cracker
  if not (c and c.valid) then return 0 end
  return c.products_finished + (c.crafting_progress > 0 and 1 or 0)
end

local function heavy_spent()
  return S.fluids.get_output_count("heavy-oil")
end

local function picket(list)
  local alive, ammo = 0, 0
  for _, e in ipairs(list) do
    if e and e.valid then
      alive = alive + 1
      ammo = ammo + e.get_inventory(defines.inventory.turret_ammo).get_item_count("firearm-magazine")
    end
  end
  return alive, ammo
end

local function fluid(e, name)
  if e and e.valid then return e.get_fluid_count(name) end
  return 0
end

local function new_second()
  return {wrong = {iron = 0, copper = 0, steel = 0}, starts = 0, offgrid = 0}
end

local function track(sec, key, v)
  local lo, hi = key .. "_min", key .. "_max"
  if sec[lo] == nil or v < sec[lo] then sec[lo] = v end
  if sec[hi] == nil or v > sec[hi] then sec[hi] = v end
end

local function begin()
  dst.stop_rehearsal(true)
  S.inspect = dst.world_inspect(true)
  local surface = game.surfaces[1]
  local player = game.players[1]
  S.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  S.player = player and {force = player.force.name, surface = player.surface.name, has_character = player.character ~= nil} or {}
  S.scaffold, S.others, S.nonfinite, S.ghosts = census()
  S.raw = {}
  for _, item in ipairs(RAW) do S.raw[item] = true end
  S.customer, S.customer_grid, S.engine, S.intake = at("customer"), at("customer_grid"), at("engine"), at("intake")
  S.refinery, S.cracker, S.flamer, S.repairs = at("refinery"), at("cracker"), at("flamer"), at("repairs")
  S.tanks = {heavy = at("heavy_tank"), light = at("light_tank"), gas = at("gas_tank")}
  S.crude = at("crude_tank")
  S.light_fuel, S.gas_fuel, S.boilers, S.north, S.south, S.walls = {}, {}, {}, {}, {}, {}
  for _, role in ipairs(spec.groups.light_fuel) do S.light_fuel[#S.light_fuel + 1] = at(role) end
  for _, role in ipairs(spec.groups.gas_fuel) do S.gas_fuel[#S.gas_fuel + 1] = at(role) end
  for _, role in ipairs(spec.groups.boilers) do S.boilers[#S.boilers + 1] = at(role) end
  for _, role in ipairs(spec.groups.north) do S.north[#S.north + 1] = at(role) end
  for _, role in ipairs(spec.groups.south) do S.south[#S.south + 1] = at(role) end
  for _, role in ipairs(spec.groups.walls) do S.walls[#S.walls + 1] = at(role) end
  S.nests = {north = at("nest_north"), south = at("nest_south")}
  S.docks = {}
  for key, d in pairs(spec.docks) do
    S.docks[key] = {chest = at(d.chest), consumer = at(d.consumer), plate = d.plate, batch = d.batch}
  end
  local excluded = {}
  S.imports = {}
  for _, role in ipairs(spec.groups.imports) do
    local e = at(role)
    S.imports[role] = contents(e)
    if e then excluded[e.unit_number] = true end
  end
  S.tank_start = {}
  for _, role in ipairs(spec.groups.sealed_tanks) do S.tank_start[role] = fluid(at(role), spec.roles[role][4]) end
  S.customer_production = S.customer and S.customer.valid and S.customer.power_production or nil
  S.lines, S.inventories = {}, {}
  for _, e in ipairs(surface.find_entities_filtered{type = {"transport-belt", "underground-belt", "splitter"}}) do
    for i = 1, e.get_max_transport_line_index() do S.lines[#S.lines + 1] = e.get_transport_line(i) end
  end
  S.inserters = surface.find_entities_filtered{type = "inserter"}
  local kinds = {container = defines.inventory.chest, ["logistic-container"] = defines.inventory.chest,
    furnace = defines.inventory.furnace_source, ["assembling-machine"] = defines.inventory.assembling_machine_input}
  for _, e in ipairs(surface.find_entities_filtered{type = {"inserter", "container", "logistic-container", "furnace", "assembling-machine", "boiler"}}) do
    local kind = kinds[e.type]
    if kind and not excluded[e.unit_number] then S.inventories[#S.inventories + 1] = e.get_inventory(kind) end
    local fuel = e.get_fuel_inventory()
    if fuel then S.inventories[#S.inventories + 1] = fuel end
  end
  S.fluid_entities = surface.find_entities_filtered{type = {"pipe", "pipe-to-ground", "pump", "storage-tank", "assembling-machine", "fluid-turret"}}
  S.items = game.forces.player.get_item_production_statistics(surface)
  S.fluids = game.forces.player.get_fluid_production_statistics(surface)
  S.base = {
    iron_ore = S.items.get_output_count("iron-ore"), copper_ore = S.items.get_output_count("copper-ore"),
    solid_fuel = S.items.get_output_count("solid-fuel"), mags = S.items.get_input_count("firearm-magazine"),
    heavy_made = S.fluids.get_input_count("heavy-oil"), heavy_spent = heavy_spent(),
    refinery = S.refinery and S.refinery.valid and S.refinery.products_finished or 0,
    cracks = cracks_finished(), cracks_started = cracks_started(), light = sum_crafts(S.light_fuel), gas = sum_crafts(S.gas_fuel),
    elec = S.customer_grid and S.customer_grid.valid and S.customer_grid.electric_network_statistics.get_input_count("electric-energy-interface") or 0,
  }
  S.ship0 = {}
  for key, d in pairs(S.docks) do S.ship0[key] = d.consumer and d.consumer.valid and d.consumer.products_finished or 0 end
  S.boiler_fuel = {}
  for i = 1, #S.boilers do S.boiler_fuel[i] = 0 end
  S.seconds, S.raids, S.sec = {}, {}, new_second()
end

local function boiler_starts()
  local started = 0
  for i, boiler in ipairs(S.boilers) do
    local energy = 0
    if boiler and boiler.valid then
      local burner = boiler.burner
      local fuel = burner.currently_burning
      if fuel and fuel.name.name == "solid-fuel" then energy = burner.remaining_burning_fuel end
    end
    if energy > S.boiler_fuel[i] then started = started + 1 end
    S.boiler_fuel[i] = energy
  end
  return started
end

local function spawn_raid(phase, n)
  local prof = spec.phases[phase]
  local nest = S.nests[prof.flank]
  local event = {phase = phase, flank = prof.flank, tick = n, heavy_spent = heavy_spent() - S.base.heavy_spent, cracks_started = cracks_started() - S.base.cracks_started, spawned = 0}
  S.raids[#S.raids + 1] = event
  if not (nest and nest.valid) then return end
  local raid = spec.raid[prof.flank]
  local s = nest.surface
  local staging = {x = nest.position.x, y = raid.approach}
  local group = s.create_unit_group{position = staging, force = "enemy"}
  local units = {}
  for i, count in ipairs(prof.brood) do
    for _ = 1, count do
      local pos = s.find_non_colliding_position(spec.raid_units[i], staging, 4, 0.5)
      local unit = pos and s.create_entity{name = spec.raid_units[i], position = pos, force = "enemy"}
      if unit then
        group.add_member(unit)
        units[#units + 1] = unit
      end
    end
  end
  group.set_command{type = defines.command.attack_area, destination = {raid.target[1], raid.target[2]}, radius = raid.radius, distraction = defines.distraction.by_enemy}
  group.start_moving()
  event.spawned = #units
  S.raid_units, S.raid_event = units, event
end

local function alive(units)
  local n = 0
  for _, u in ipairs(units or {}) do if u.valid then n = n + 1 end end
  return n
end

local function cumulative(sec)
  local b = S.base
  for key, d in pairs(S.docks) do
    sec["ship_" .. key] = d.consumer and d.consumer.valid and (d.consumer.products_finished - S.ship0[key]) * d.batch or 0
  end
  sec.iron_ore = S.items.get_output_count("iron-ore") - b.iron_ore
  sec.copper_ore = S.items.get_output_count("copper-ore") - b.copper_ore
  sec.solid_fuel_used = S.items.get_output_count("solid-fuel") - b.solid_fuel
  sec.magazines = S.items.get_input_count("firearm-magazine") - b.mags
  sec.refinery = (S.refinery and S.refinery.valid and S.refinery.products_finished or 0) - b.refinery
  sec.cracks = cracks_finished() - b.cracks
  sec.cracks_started = cracks_started() - b.cracks_started
  sec.light_fuel = sum_crafts(S.light_fuel) - b.light
  sec.gas_fuel = sum_crafts(S.gas_fuel) - b.gas
  sec.crude = fluid(S.crude, "crude-oil")
  sec.elec = (S.customer_grid and S.customer_grid.valid and S.customer_grid.electric_network_statistics.get_input_count("electric-energy-interface") or 0) - b.elec
  sec.charge = S.customer and S.customer.valid and S.customer.energy or 0
  sec.heavy_made = S.fluids.get_input_count("heavy-oil") - b.heavy_made
  sec.heavy_spent = heavy_spent() - b.heavy_spent
  local stock = 0
  for _, e in ipairs(S.fluid_entities) do if e.valid then stock = stock + e.get_fluid_count("heavy-oil") end end
  sec.heavy_stock = stock
  sec.raw_ground = raw_on_ground()
  sec.north_alive, sec.north_ammo = picket(S.north)
  sec.south_alive, sec.south_ammo = picket(S.south)
  sec.flamer_alive = S.flamer and S.flamer.valid and 1 or 0
  local walls = 0
  for _, w in ipairs(S.walls) do if w and w.valid then walls = walls + 1 end end
  sec.walls = walls
  sec.repair_packs = S.repairs and S.repairs.valid and S.repairs.get_item_count("repair-pack") or 0
  sec.raiders_alive = alive(S.raid_units)
end

local function step(n)
  local phase, e
  if n <= spec.settle_ticks then
    phase, e = 0, n
    if n == 1 then apply(1, 0) end
  else
    phase = math.floor((n - spec.settle_ticks - 1) / spec.phase_ticks) + 1
    e = n - spec.settle_ticks - (phase - 1) * spec.phase_ticks
    if e == 1 then
      apply(phase, n - 1)
      S.raid_units, S.raid_event = nil, nil
    end
    if e == spec.raid_tick then spawn_raid(phase, n) end
  end
  local prof = S.profile
  local elapsed = n - S.profile_tick
  if S.intake and S.intake.valid then S.intake.disabled_by_script = elapsed % prof.crude >= prof.pulse end
  for key, d in pairs(S.docks) do
    if d.consumer and d.consumer.valid then
      local orders = 1 + math.floor(elapsed / (prof.period[key] * d.batch))
      d.consumer.disabled_by_script = d.consumer.products_finished >= d.first + orders
    end
  end
  local sec = S.sec
  sec.starts = sec.starts + boiler_starts()
  track(sec, "raw", raw_in_process())
  for key, tank in pairs(S.tanks) do track(sec, key, fluid(tank, spec.tank_fluids[key])) end
  track(sec, "flamer_heavy", fluid(S.flamer, "heavy-oil"))
  for key, d in pairs(S.docks) do
    if d.chest and d.chest.valid then
      local inv = d.chest.get_inventory(defines.inventory.chest)
      local wrong = inv.get_item_count() - inv.get_item_count(d.plate)
      if wrong > sec.wrong[key] then sec.wrong[key] = wrong end
    end
  end
  if not (S.customer and S.customer.valid and S.engine and S.engine.valid
      and S.customer.electric_network_id ~= nil and S.customer.electric_network_id == S.engine.electric_network_id) then
    sec.offgrid = sec.offgrid + 1
  end
  local ev = S.raid_event
  if ev and not ev.cleared_tick and alive(S.raid_units) == 0 then
    ev.cleared_tick = n
    ev.cleared_heavy_spent = heavy_spent() - S.base.heavy_spent
    ev.cleared_cracks_started = cracks_started() - S.base.cracks_started
  end
  if n % 60 == 0 then
    sec.p = phase
    cumulative(sec)
    S.seconds[#S.seconds + 1] = sec
    S.sec = new_second()
  end
end

local function finish(n)
  dst.write_trace(input.world_id, {
    schema = "island-smelter-trace-v1",
    init_tick = S.init_tick,
    ticks = n,
    inspect = S.inspect,
    actor = S.actor,
    player = S.player,
    scaffold = S.scaffold,
    others = S.others,
    nonfinite = S.nonfinite,
    ghosts = S.ghosts,
    imports = S.imports,
    sealed_tanks = S.tank_start,
    customer_power_production = S.customer_production,
    rollups_1hz = S.seconds,
    raids = S.raids,
  }, input.source_sha256)
end

script.on_init(function()
  S.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = S.n + 1
  S.n = n
  if n == 1 then begin() end
  step(n)
  if n == input.ticks then finish(n) end
end)
