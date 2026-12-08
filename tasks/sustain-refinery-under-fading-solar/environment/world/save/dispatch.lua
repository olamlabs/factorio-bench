local shifts = {
  [1] = {tank = {-9.5, 93.5}, fluid = 'lubricant', sun = 0.75},
  [2] = {fluid = 'light-oil', sun = 0.65},
}

local function update()
  if storage.rehearsal_stopped then return end
  local handover = storage.handover_tick
  if not handover then return end
  local surface = game.surfaces[1]
  local day = surface.ticks_per_day
  local elapsed = game.tick - handover
  if (elapsed - 1) % day ~= 0 then return end
  local shift = shifts[(elapsed - 1) / day]
  if not shift then return end
  local tank = surface.find_entity('storage-tank', shift.tank or storage.light_oil_dispatch)
  local stock = tank and tank.get_fluid_count(shift.fluid) or 0
  local loaded = stock > 0 and tank.remove_fluid{name = shift.fluid, amount = stock} or 0
  surface.solar_power_multiplier = shift.sun
  storage.dispatch = storage.dispatch or {}
  storage.dispatch[#storage.dispatch + 1] = {
    tick = game.tick, fluid = shift.fluid, loaded = loaded, solar_multiplier = shift.sun,
  }
end

remote.add_interface('dst_world', {
  inspect = function()
    return {schema_version = 'v2', handover_tick = storage.handover_tick, rehearsal_stopped = storage.rehearsal_stopped == true}
  end,
  stop_rehearsal = function()
    storage.rehearsal_stopped = true
    return true
  end,
  start_shift = function()
    storage.rehearsal_stopped = false
    storage.handover_tick = game.tick
    storage.dispatch = {}
    storage.hold = {}
    return {ok = true, handover_tick = storage.handover_tick}
  end,
})

return {on_nth_tick={[1]=update}}
