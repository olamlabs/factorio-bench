local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}

local function at(fixture)
  local e = game.surfaces[1].find_entity(fixture[1], {fixture[2], fixture[3]})
  if e and e.valid then return e end
  return nil
end

local function count(fixture, item)
  local e = at(fixture)
  if not e then return nil end
  return e.get_item_count(item)
end

local function boilers()
  local fueled, coal = 0, 0
  for _, e in pairs(game.surfaces[1].find_entities_filtered{name = "boiler", area = spec.boiler_area}) do
    local fuel = e.get_fuel_inventory()
    coal = coal + fuel.get_item_count("coal")
    if e.burner.remaining_burning_fuel > 0 or not fuel.is_empty() then fueled = fueled + 1 end
  end
  return fueled, coal
end

local function sample(n)
  local stats = game.forces.player.get_item_production_statistics(game.surfaces[1])
  local produced = {}
  for key, item in pairs(spec.items) do produced[key] = stats.get_input_count(item) end
  local dock = state.dock
  local fueled, boiler_coal = boilers()
  return {
    t = n - 1,
    produced = produced,
    dispatch = dock and dock.valid and dock.get_item_count(spec.dispatch.item) or 0,
    reserve_coal = count(spec.coal_reserve, "coal"),
    west_copper = count(spec.west_stock, "copper-plate"),
    campus_boards = count(spec.campus_boards, "electronic-circuit"),
    fueled_boilers = fueled,
    boiler_coal = boiler_coal,
  }
end

local function begin()
  state.start_tick = game.tick
  state.has_dst_world = remote.interfaces.dst_world ~= nil
  dst.stop_rehearsal(false)
  state.actor = dst.actor_audit{
    expected_seats = 1,
    permission_group = spec.permission_group,
    denied_actions = spec.denied_actions,
  }
  local fixture = spec.dispatch.fixture
  local dock = at(fixture)
  state.dock = dock
  state.dispatch = {found = dock ~= nil, collected = 0}
  if dock then
    state.dispatch.name = dock.name
    state.dispatch.x = dock.position.x
    state.dispatch.y = dock.position.y
    state.dispatch.force = dock.force.name
    state.dispatch.minable = dock.minable
    local held = dock.get_item_count(spec.dispatch.item)
    if held > 0 then
      state.dispatch.collected = dock.remove_item{name = spec.dispatch.item, count = held}
    end
  end
  state.samples = {sample(1)}
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then
    begin()
  elseif (n - 1) % spec.sample_ticks == 0 then
    state.samples[#state.samples + 1] = sample(n)
  end
  if n == input.ticks then
    dst.write_trace(input.world_id, {
      schema = "build-to-spec-trace-v1",
      init_tick = state.init_tick,
      start_tick = state.start_tick,
      ticks = n,
      has_dst_world = state.has_dst_world,
      actor = state.actor,
      dispatch = state.dispatch,
      samples = state.samples,
    }, input.source_sha256)
  end
end)
