local GOODS = {"stone-brick", "stone-wall", "landfill"}
local ORDERS = {
  {{"stone-brick", 32}, {"stone-wall", 1}},
  {{"stone-brick", 48}, {"landfill", 1}},
  {{"stone-wall", 4}, {"landfill", 1}},
}
local DAYS = {{1, 2, 3}, {2, 1, 3}, {3, 2, 1}, {1, 3, 2}, {2, 3, 1}, {3, 1, 2}}
local GOLDEN = 0.6180339887498949
local PICKUPS = {{0.37, 0.49}, {0.49, 0.61}, {0.61, 0.79}}
local SWEEP_INTERVAL = 60
local PERMUTATIONS = {{1, 4, 6}, {5, 2, 3}, {3, 6, 1}, {2, 5, 4}, {4, 1, 2}, {6, 3, 5}}
local LOCKED = {"solar-panel", "accumulator", "steam-engine", "boiler", "offshore-pump", "steam-turbine", "nuclear-reactor",
  "heat-exchanger", "heat-pipe", "laser-turret", "electric-mining-drill", "burner-mining-drill",
  "stone-furnace", "steel-furnace", "electric-furnace"}

local function tick_of_day(surface, daytime)
  return math.floor(daytime * surface.ticks_per_day + 0.5)
end

local function pickup_at(surface)
  local tick = tick_of_day(surface, surface.daytime)
  for index, window in ipairs(PICKUPS) do
    if tick >= tick_of_day(surface, window[1]) and tick < tick_of_day(surface, window[2]) then return index end
  end
end

local function describe(order)
  return {"", "[item=", order[1][1], "] and [item=", order[2][1], "]"}
end

local function set_board(display, order)
  local behavior = display.get_or_create_control_behavior()
  local section = behavior.get_section(1) or behavior.add_section()
  section.filters = {}
  for slot, part in ipairs(order or {}) do
    section.set_slot(slot, {value = {type = "item", name = part[1], quality = "normal"}, min = part[2]})
  end
end

local function seal_intake(intake)
  local inventory = intake.get_inventory(defines.inventory.chest)
  if inventory.get_bar() ~= 3 then inventory.set_bar(3) end
end

local function settings_pasted(event)
  local dispatch = storage.brick_dispatch
  if dispatch and event.destination == dispatch.works.intake then seal_intake(event.destination) end
end

local function resume_dock()
  local dispatch = storage.brick_dispatch
  local works = dispatch and dispatch.works
  if works and works.resume_tick == game.tick then
    set_board(works.order, ORDERS[works.order_index])
    works.parts.unloader.active = true
    works.resume_tick = nil
  end
end

local function update()
  local dispatch = storage.brick_dispatch
  if not dispatch then return end
  for _, entity in ipairs(dispatch.locked or {}) do
    if entity.valid then
      for _, connector in pairs(entity.get_wire_connectors(false)) do connector.disconnect_all(defines.wire_origin.player) end
    end
  end
  local works = dispatch.works
  local intake_green = works.intake and works.intake.valid and works.intake.get_wire_connector(defines.wire_connector_id.circuit_green, false)
  if intake_green then intake_green.disconnect_all(defines.wire_origin.player) end
  if works.intake and works.intake.valid then seal_intake(works.intake) end
  local surface = game.surfaces[1]
  local pickup = pickup_at(surface)
  if pickup ~= works.pickup then
    if pickup == 1 and works.pickup ~= 1 then works.day = works.day + 1 end
    works.pickup = pickup
    local row = works.rows and works.rows[works.day % #works.rows + 1] or math.floor(works.day * GOLDEN % 1 * #DAYS) + 1
    works.order_index = pickup and DAYS[row][pickup]
    local order = works.order_index and ORDERS[works.order_index]
    works.parts.unloader.active = false
    set_board(works.order, nil)
    set_board(works.board, order)
    works.resume_tick = game.tick + 4
    if works.order_index then
      game.print({"", "Works order board: ", describe(ORDERS[works.order_index]), "."})
    end
  end
  local daytime = tick_of_day(surface, surface.daytime)
  local open = daytime >= tick_of_day(surface, surface.morning) and daytime < tick_of_day(surface, 0.85)
  local behavior = dispatch.clock.get_or_create_control_behavior()
  if behavior.enabled == open then return end
  behavior.enabled = open
  game.print(open and "Morning shift: brick crates open and reclamation resumes."
    or "Brick dispatch: loading crates closed until morning.")
end

local function relock()
  for _, name in ipairs(LOCKED) do game.forces.player.recipes[name].enabled = false end
end

remote.add_interface("siege", {
  relock = relock,
  dock_schedule = function()
    local surface = game.surfaces[1]
    return PICKUPS, ORDERS, tick_of_day(surface, surface.daytime), SWEEP_INTERVAL
  end,
  permutation = function(index)
    storage.brick_dispatch.works.rows = PERMUTATIONS[index]
    storage.night_raids.raid_count = index - 1
  end,
})

return {on_nth_tick = {[SWEEP_INTERVAL] = update}, events = {
  [defines.events.on_tick] = resume_dock,
  [defines.events.on_entity_settings_pasted] = settings_pasted,
  [defines.events.on_research_finished] = relock,
}}
