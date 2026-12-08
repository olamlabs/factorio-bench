local function update()
  if storage.rehearsal_stopped then return end
  local depot = storage.pc_evening
  if not depot or not depot.clock or not depot.clock.valid then return end
  local surface = game.surfaces[depot.surface_index]
  if not surface then return end
  local daytime = surface.daytime
  local running = daytime >= depot.shift_start and daytime < depot.shift_end
  local clock = depot.clock.get_or_create_control_behavior()
  if clock.enabled ~= running then clock.enabled = running end
end

remote.add_interface('dst_world', {
  inspect = function()
    return {schema_version = 'v2', rehearsal_stopped = storage.rehearsal_stopped == true}
  end,
  stop_rehearsal = function()
    storage.rehearsal_stopped = true
    return true
  end,
})

return {events = {[defines.events.on_tick] = update}, on_init = update,
  on_configuration_changed = update}
