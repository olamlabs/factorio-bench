local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0, parts = {}, fuel = {}, standing = {}, minutes = {}, launches = {}}

local function produced()
  local stats = game.forces.player.get_item_production_statistics(game.surfaces[1])
  return stats.get_input_count("rocket-part"), stats.get_input_count("rocket-fuel")
end

local function standing()
  return state.silo and state.silo.valid and 1 or 0
end

local function census(n)
  local s = game.surfaces[1]
  state.minutes[#state.minutes + 1] = {
    n = n,
    reactors = s.count_entities_filtered{name = "nuclear-reactor", force = "player"},
    exchangers = s.count_entities_filtered{name = "heat-exchanger", force = "player"},
    silos = s.count_entities_filtered{name = "rocket-silo", force = "player"},
    silo_health = standing() == 1 and state.silo.health or 0,
    spawners = s.count_entities_filtered{area = spec.siege_area, type = "unit-spawner", force = "enemy"},
    enemies = s.count_entities_filtered{area = spec.siege_area, type = "unit", force = "enemy"},
  }
end

local function begin()
  local hook = remote.interfaces.annex_siege
  assert(hook and hook.begin_hold, "missing remote.interfaces.annex_siege.begin_hold")
  state.actor = dst.actor_audit{
    expected_seats = 1,
    permission_group = spec.permission_group,
    denied_actions = spec.denied_actions,
  }
  local silo = game.surfaces[1].find_entity("rocket-silo", spec.silo_position)
  if silo and silo.force.name == "player" then
    state.silo = silo
    state.silo_fact = {unit_number = silo.unit_number, x = silo.position.x, y = silo.position.y}
  end
  state.base_parts, state.base_fuel = produced()
  state.peaceful_mode = game.surfaces[1].peaceful_mode
  remote.call("annex_siege", "begin_hold")
  state.hold_start_tick = game.tick
  census(1)
end

local function step(n)
  if state.silo and not state.silo_lost_n and not state.silo.valid then state.silo_lost_n = n end
  if n > 1 and (n - 1) % 60 == 0 then
    local parts, fuel = produced()
    local k = (n - 1) / 60
    state.parts[k] = parts - state.base_parts
    state.fuel[k] = fuel - state.base_fuel
    state.standing[k] = standing()
    if k % 60 == 0 then census(n) end
  end
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_rocket_launched, function()
  state.launches[#state.launches + 1] = state.n
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then begin() end
  step(n)
  if n == input.ticks then
    dst.write_trace(input.world_id, {
      schema = "rocket-steam-annex-trace-v2",
      init_tick = state.init_tick,
      hold_start_tick = state.hold_start_tick,
      ticks = n,
      actor = state.actor,
      peaceful_mode = state.peaceful_mode,
      silo = state.silo_fact,
      silo_lost_n = state.silo_lost_n,
      parts = state.parts,
      fuel = state.fuel,
      standing = state.standing,
      minutes = state.minutes,
      launches = state.launches,
    }, input.source_sha256)
  end
end)
