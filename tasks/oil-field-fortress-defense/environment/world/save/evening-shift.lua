local function update()
  local depot = storage.pc_evening
  if not depot or not depot.clock or not depot.clock.valid then return end
  local surface = game.surfaces[depot.surface_index]
  if not surface then return end
  local daytime = surface.daytime
  local running = daytime >= depot.shift_start and daytime < depot.shift_end
  local clock = depot.clock.get_or_create_control_behavior()
  if clock.enabled ~= running then clock.enabled = running end
end

return {events = {[defines.events.on_tick] = update}, on_init = update,
  on_configuration_changed = update}
