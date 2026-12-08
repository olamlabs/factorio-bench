
local world = require('world')
local shift = require('shift')
local profiles = require('profiles')
local shift_event = script.generate_event_name()

local function profile_names()
  local names = {}
  for name in pairs(profiles) do if name ~= 'drill' then names[#names + 1] = name end end
  table.sort(names)
  return names
end

remote.add_interface('alarm_shift', {
  start = function(name) storage.rehearsal_stopped = false; shift.start(name, false, true) end,
  shift_event = function() return shift_event end,
  profiles = profile_names,
})

remote.add_interface('dst_world', {
  inspect = function()
    return {
      schema_version = 'v2',
      profiles = profile_names(),
      character_unit = storage.character_unit,
      shift_event = shift_event,
    }
  end,
  stop_rehearsal = function()
    storage.rehearsal_stopped = true
    return true
  end,
  reset_shift = function()
    storage.rehearsal_stopped = true
    return shift.reset_fast()
  end,
  start_shift = function(opts)
    opts = opts or {}
    storage.rehearsal_stopped = false
    shift.start(opts.profile or 'p01', false, opts.fast_reset ~= false)
    return {ok = true, event_id = shift_event}
  end,
})

script.on_init(function()
  local s = game.surfaces[1]
  local settings = s.map_gen_settings
  settings.default_enable_all_autoplace_controls = false
  settings.autoplace_settings = {entity = {treat_missing_as_default = false, settings = {}}, decorative = {treat_missing_as_default = false, settings = {}}}
  settings.water = 0
  settings.cliff_settings = {cliff_elevation_interval = 0, cliff_elevation_0 = 0}
  s.map_gen_settings = settings
  s.request_to_generate_chunks({0, 0}, 3)
  s.force_generate_chunk_requests()
  for _, entity in pairs(s.find_entities()) do entity.destroy() end
  s.generate_with_lab_tiles = false
  s.always_day = true
  s.peaceful_mode = true
  local tiles = {}
  for x = -40, 40 do
    for y = -32, 32 do tiles[#tiles + 1] = {name = 'refined-concrete', position = {x, y}} end
  end
  s.set_tiles(tiles)
  game.forces.player.technologies['circuit-network'].researched = true
  game.forces.player.technologies['railway'].researched = true
  storage.live = world.build(s)
end)

script.on_event(defines.events.on_player_created, function(event)
  local p = game.get_player(event.player_index)
  p.admin = false
  p.cheat_mode = false
  if event.player_index ~= 1 then
    p.clear_items_inside()
    p.set_controller{type = defines.controllers.spectator}
    return
  end
  if storage.character_unit then return end
  if p.controller_type == defines.controllers.cutscene then p.exit_cutscene() end
  if not p.character then p.create_character() end
  storage.character_unit = p.character.unit_number
  p.teleport({0, 6})
  p.clear_items_inside()
  p.insert{name = 'display-panel', count = 12}
  p.insert{name = 'arithmetic-combinator', count = 36}
  p.insert{name = 'decider-combinator', count = 36}
  p.insert{name = 'constant-combinator', count = 6}
  p.insert{name = 'medium-electric-pole', count = 28}
  p.zoom = 1.3
end)

script.on_event(defines.events.on_tick, function() shift.tick(shift_event) end)
