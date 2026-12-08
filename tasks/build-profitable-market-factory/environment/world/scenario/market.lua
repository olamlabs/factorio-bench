local economy = require("economy")
local map = require("map")

local market = {}

market.pickup = 600
market.phase_pickups = 10
market.sim_ticks = 36000
market.skus = {"iron-gear-wheel", "electronic-circuit", "inserter", "automation-science-pack", "fast-inserter"}
market.price_signals = {"signal-G", "signal-C", "signal-I", "signal-S", "signal-F"}
market.cap_signals = {"signal-1", "signal-2", "signal-3", "signal-4", "signal-5"}
local profiles = {
  base = {price = {10, 14, 28, 15, 62}, cap = {16, 12, 8, 10, 3}},
  gear_surge = {price = {36, 8, 17, 9, 37}, cap = {40, 16, 0, 12, 0}},
  circuit_surge = {price = {7, 45, 19, 10, 45}, cap = {30, 40, 10, 0, 4}},
  inserter_surge = {price = {7, 9, 99, 10, 56}, cap = {30, 10, 24, 0, 4}},
  science_surge = {price = {7, 9, 19, 54, 44}, cap = {30, 0, 10, 8, 0}},
  fast_surge = {price = {5, 8, 19, 10, 225}, cap = {40, 20, 16, 8, 12}},
  bait_embargo = {price = {9, 10, 28, 54, 225}, cap = {24, 16, 12, 0, 0}},
  squeeze = {price = {7, 45, 19, 10, 150}, cap = {30, 4, 10, 10, 3}},
  inversion_flip = {price = {36, 7, 17, 54, 44}, cap = {20, 20, 12, 16, 6}},
  gear_flood = {price = {4, 9, 19, 10, 160}, cap = {45, 12, 10, 8, 8}}
}
local sample = {"base", "gear_surge", "circuit_surge", "bait_embargo", "inversion_flip", "squeeze"}
local reversed = {}
for i = #sample, 1, -1 do reversed[#reversed + 1] = sample[i] end
local schedules = {
  fast_heavy = {"fast_surge", "base", "fast_surge", "gear_flood", "bait_embargo", "fast_surge"},
  inserter_heavy = {"inserter_surge", "inserter_surge", "base", "squeeze", "inserter_surge", "gear_surge"},
  science_heavy = {"science_surge", "bait_embargo", "science_surge", "circuit_surge", "science_surge", "base"},
  gear_circuit_alternating = {"gear_surge", "circuit_surge", "gear_surge", "squeeze", "circuit_surge", "gear_flood"},
  embargo_rotation = {"bait_embargo", "gear_surge", "science_surge", "bait_embargo", "inserter_surge", "fast_surge"},
  mid_shift_inversion = {"base", "inversion_flip", "gear_surge", "inversion_flip", "fast_surge", "science_surge"},
  deep_squeeze = {"squeeze", "squeeze", "base", "squeeze", "circuit_surge", "squeeze"},
  reversed_standard = reversed
}
market.schedule_names = {
  "fast_heavy", "inserter_heavy", "science_heavy", "gear_circuit_alternating",
  "embargo_rotation", "mid_shift_inversion", "deep_squeeze", "reversed_standard"
}
market.standard = {}
for i, name in ipairs(sample) do market.standard[i] = profiles[name] end
market.schedules = {}
for name, phases in pairs(schedules) do
  market.schedules[name] = {}
  for i, profile in ipairs(phases) do market.schedules[name][i] = profiles[profile] end
end

local function phase(sim, interval)
  return sim.sequence[math.floor(interval / market.phase_pickups) + 1]
end

local function broadcast(sim, interval)
  local current = phase(sim, interval)
  local section = sim.board.get_or_create_control_behavior().get_section(1)
  for i = 1, #market.skus do
    section.set_slot(i, {value = {type = "virtual", name = market.price_signals[i], quality = "normal"}, min = current.price[i]})
    section.set_slot(#market.skus + i, {value = {type = "virtual", name = market.cap_signals[i], quality = "normal"}, min = current.cap[i]})
  end
end

local function sell(sim, interval)
  local current = phase(sim, interval)
  local inventory = sim.dock.get_inventory(defines.inventory.chest)
  for i, sku in ipairs(market.skus) do
    local count = math.min(inventory.get_item_count(sku), current.cap[i])
    if count > 0 then
      inventory.remove{name = sku, count = count}
      sim.income = sim.income + count * current.price[i]
      sim.sold[i] = sim.sold[i] + count
    end
  end
end

local function finish(sim)
  sim.finished = true
  sim.balance = sim.start_balance + sim.income
  local best = storage.best
  if not best or sim.balance > best.balance then
    storage.best = {balance = sim.balance, income = sim.income, profile = sim.name}
  end
end

local reset_inventories = {
  ["assembling-machine"] = {defines.inventory.assembling_machine_input, defines.inventory.assembling_machine_output},
  ["furnace"] = {defines.inventory.furnace_source, defines.inventory.furnace_result},
  ["container"] = {defines.inventory.chest}
}
local removed = {
  ["character"] = true, ["construction-robot"] = true, ["logistic-robot"] = true, ["entity-ghost"] = true,
  ["tile-ghost"] = true, ["item-entity"] = true, ["item-request-proxy"] = true,
  ["deconstructible-tile-proxy"] = true
}

local function clear_buffers(surface)
  for _, entity in pairs(surface.find_entities()) do
    local kind = entity.type
    if economy.idle_types[kind] then entity.active = true end
    if removed[kind] then
      entity.destroy()
    elseif kind == "transport-belt" or kind == "underground-belt" or kind == "splitter" then
      for line = 1, entity.get_max_transport_line_index() do entity.get_transport_line(line).clear() end
    elseif kind == "inserter" then
      entity.held_stack.clear()
    elseif reset_inventories[kind] then
      for _, index in ipairs(reset_inventories[kind]) do entity.get_inventory(index).clear() end
    end
  end
end

function market.start(sequence, name, start_balance)
  assert(not storage.sim, "a run is already in progress")
  local build = game.surfaces[1]
  local surface = game.create_surface("sim", build.map_gen_settings)
  surface.always_day = true
  local area = {{-map.window, -map.window}, {map.window, map.window}}
  build.clone_area{source_area = area, destination_area = area, destination_surface = surface,
    clone_tiles = true, clone_entities = true, clone_decoratives = false, clear_destination_entities = true,
    expand_map = true}
  clear_buffers(surface)
  map.reset_resources(surface)
  local sim = {
    surface = surface, start = game.tick, sequence = sequence, name = name, start_balance = start_balance,
    income = 0, sold = {0, 0, 0, 0, 0},
    dock = assert(surface.find_entity("wooden-chest", map.dock)),
    board = assert(surface.find_entity("constant-combinator", map.board))
  }
  sim.dock.get_inventory(defines.inventory.chest).set_bar(map.dock_slots + 1)
  storage.sim = sim
  broadcast(sim, 0)
  return sim
end

function market.tick()
  local sim = storage.sim
  if not sim or sim.finished then return end
  local offset = game.tick - sim.start
  if offset <= 0 or offset % market.pickup ~= 0 then return end
  local interval = offset / market.pickup
  sell(sim, interval - 1)
  if offset >= market.sim_ticks then
    finish(sim)
    return
  end
  broadcast(sim, interval)
end

function market.result()
  local sim = storage.sim
  if not sim then return nil end
  return {name = sim.name, finished = sim.finished or false, ticks = game.tick - sim.start, income = sim.income,
    start_balance = sim.start_balance, balance = sim.balance, sold = sim.sold}
end

return market
