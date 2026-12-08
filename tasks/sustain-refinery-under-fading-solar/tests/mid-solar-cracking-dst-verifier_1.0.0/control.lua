local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0, samples = {}, crafted = {}, tank_checks = {}}

local function tank(position)
  return game.surfaces[1].find_entity("storage-tank", position)
end

local function tank_fluid(position, fluid)
  local found = tank(position)
  if not found then return 0 end
  return found.get_fluid_count(fluid)
end

local function check_tanks(e)
  state.tank_checks[#state.tank_checks + 1] = {e, tank(spec.light_oil_dispatch) ~= nil, tank(spec.lubricant_dispatch) ~= nil}
end

local function sample(e)
  local surface = game.surfaces[1]
  local items = game.forces.player.get_item_production_statistics(surface)
  local fluids = game.forces.player.get_fluid_production_statistics(surface)
  local row = {
    e = e,
    items = {},
    fluids = {},
    light_oil_dispatch = tank_fluid(spec.light_oil_dispatch, "light-oil"),
    lubricant_dispatch = tank_fluid(spec.lubricant_dispatch, "lubricant"),
    solar = surface.solar_power_multiplier,
  }
  for i, name in ipairs(spec.items) do row.items[i] = items.get_input_count(name) end
  for i, name in ipairs(spec.fluids) do row.fluids[i] = fluids.get_input_count(name) end
  state.samples[#state.samples + 1] = row
end

local function begin()
  state.inspect = dst.world_inspect(true)
  dst.stop_rehearsal(true)
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  local started = dst.start_shift({}, true)
  game.surfaces[1].solar_power_multiplier = 1
  state.handover_tick = started.handover_tick
  state.ticks_per_day = game.surfaces[1].ticks_per_day
end

local function finish(e)
  dst.write_trace(input.world_id, {
    schema = "mid-solar-cracking-trace-v1",
    init_tick = state.init_tick,
    handover_tick = state.handover_tick,
    final_e = e,
    ticks_per_day = state.ticks_per_day,
    inspect = state.inspect,
    actor = state.actor,
    items = spec.items,
    fluids = spec.fluids,
    samples = state.samples,
    crafted = state.crafted,
    tank_checks = state.tank_checks,
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
  begin()
end)

script.on_event(defines.events.on_player_crafted_item, function(event)
  if not state.handover_tick then return end
  state.crafted[#state.crafted + 1] = {game.tick - state.handover_tick, event.item_stack.name, event.item_stack.count}
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  local e = game.tick - state.handover_tick
  if e % spec.sample_ticks == 0 then sample(e) end
  if e == 0 or (e > spec.day_ticks and e % spec.day_ticks == 1) or n == input.ticks then check_tanks(e) end
  if n == input.ticks then finish(e) end
end)
