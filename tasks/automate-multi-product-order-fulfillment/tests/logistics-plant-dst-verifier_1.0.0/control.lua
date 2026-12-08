local dst = require('dst_lib')
local input = dst.read_input()
local world = input.world

local PRODUCTS = {'iron-gear-wheel', 'electronic-circuit', 'wooden-chest', 'inserter', 'transport-belt', 'assembling-machine-1'}
local DENIED = {
  'import_blueprint_string', 'import_blueprint', 'import_blueprints_filtered', 'open_blueprint_library_gui',
  'open_blueprint_record', 'grab_blueprint_record', 'drop_blueprint_record',
  'reassign_blueprint', 'copy_opened_blueprint', 'copy_large_opened_blueprint',
  'cycle_blueprint_book_forwards', 'cycle_blueprint_book_backwards', 'add_permission_group', 'delete_permission_group',
  'edit_permission_group', 'import_permissions_string', 'admin_action', 'toggle_map_editor', 'map_editor_action',
  'stack_transfer', 'stack_split', 'inventory_transfer', 'inventory_split', 'fast_entity_transfer', 'fast_entity_split',
  'drop_item', 'craft', 'cheat'
}
local FIXTURES = {
  manifest1 = {'steel-chest', -2.5, -3.5}, manifest2 = {'steel-chest', -2.5, 0.5}, manifest3 = {'steel-chest', -2.5, 4.5},
  manifest4 = {'steel-chest', -2.5, 8.5}, receipt = {'steel-chest', -2.5, 12.5}, request = {'requester-chest', -12.5, -4.5},
  machine1 = {'assembling-machine-3', -12.5, -8.5}, machine2 = {'assembling-machine-3', -16.5, -4.5},
  machine3 = {'assembling-machine-3', -8.5, -4.5},
  feed1 = {'long-handed-inserter', -12.5, -6.5}, feed2 = {'long-handed-inserter', -14.5, -4.5},
  feed3 = {'long-handed-inserter', -10.5, -4.5},
  out1 = {'fast-inserter', -13.5, -10.5}, out2 = {'fast-inserter', -18.5, -5.5}, out3 = {'fast-inserter', -6.5, -5.5},
  stock1 = {'passive-provider-chest', -13.5, -11.5}, stock2 = {'passive-provider-chest', -19.5, -5.5},
  stock3 = {'passive-provider-chest', -5.5, -5.5},
  return1 = {'fast-inserter', -11.5, -10.5}, return2 = {'fast-inserter', -18.5, -3.5}, return3 = {'fast-inserter', -6.5, -3.5},
  returnstock1 = {'active-provider-chest', -11.5, -11.5}, returnstock2 = {'active-provider-chest', -19.5, -3.5},
  returnstock3 = {'active-provider-chest', -5.5, -3.5},
  iron = {'passive-provider-chest', -20.5, 6.5}, cable = {'passive-provider-chest', -20.5, 8.5}, port = {'roboport', -24, 12},
  factorypole = {'substation', -14, -5}, bank = {'accumulator', -17, 1}, source = {'electric-energy-interface', -26, -12},
  sourcepole = {'medium-electric-pole', -23, -12}, switch = {'power-switch', -20, -12},
  switchpole = {'medium-electric-pole', -17, -12}, controlsource = {'electric-energy-interface', -24, 20},
  logisticpole = {'substation', -24, 18}, controlpole1 = {'substation', 4, 4}, controlpole2 = {'substation', 4, 18},
  controlroute1 = {'medium-electric-pole', -16, 18}, controlroute2 = {'medium-electric-pole', -8, 18},
  controlroute3 = {'medium-electric-pole', 0, 18},
  woodsource = {'steel-chest', -31.5, -23.5}, reserve = {'passive-provider-chest', -31.5, 25.5},
  woodload = {'fast-inserter', -30.5, -23.5}, woodunload = {'fast-inserter', -30.5, 25.5},
  loadpole = {'medium-electric-pole', -33.5, -23.5}, unloadpole = {'medium-electric-pole', -33.5, 25.5},
  loadpower = {'electric-energy-interface', -36, -23}, unloadpower = {'electric-energy-interface', -36, 25},
}
local RAILS = 41

local function yard(e) return e and e.valid and e.force.name == 'player' and not e.minable end

local function read(object, key)
  local ok, value = pcall(function() return object[key] end)
  if ok then return value end
  return nil
end

local function resolve()
  local s = game.surfaces[1]
  local f, keys, missing = {}, {}, {}
  for key, spec in pairs(FIXTURES) do
    for _, e in pairs(s.find_entities_filtered{name = spec[1], position = {spec[2], spec[3]}, radius = 0.75}) do
      if yard(e) then f[key] = e end
    end
    if f[key] then keys[f[key].unit_number] = key else missing[#missing + 1] = key end
  end
  local stock, rails = {}, 0
  for _, e in pairs(s.find_entities_filtered{type = {'locomotive', 'cargo-wagon', 'straight-rail', 'train-stop'}}) do
    if yard(e) then
      keys[e.unit_number] = e.type
      if e.type == 'straight-rail' then rails = rails + 1
      elseif e.type == 'train-stop' then
        local key = e.position.y < 0 and 'north' or 'south'
        f[key], keys[e.unit_number] = e, key
      else
        stock[#stock + 1] = e
        if e.type == 'cargo-wagon' then f.wagon = e end
      end
    end
  end
  if rails ~= RAILS then missing[#missing + 1] = 'rails:' .. rails end
  for _, key in ipairs{'north', 'south'} do if not f[key] then missing[#missing + 1] = key end end
  table.sort(missing)
  return f, keys, missing, stock
end

local function contents(inventory, out)
  if not inventory then return end
  for _, item in pairs(inventory.get_contents()) do out[item.name] = (out[item.name] or 0) + item.count end
end

local function supply_networks(e)
  local box, out, seen = e.bounding_box, {}, {}
  local area = {{box.left_top.x - 10, box.left_top.y - 10}, {box.right_bottom.x + 10, box.right_bottom.y + 10}}
  for _, pole in pairs(e.surface.find_entities_filtered{type = 'electric-pole', area = area}) do
    local d, p = pole.prototype.get_supply_area_distance(), pole.position
    local id = pole.electric_network_id
    if id and not seen[id] and p.x - d < box.right_bottom.x and p.x + d > box.left_top.x
      and p.y - d < box.right_bottom.y and p.y + d > box.left_top.y then
      seen[id] = true
      out[#out + 1] = id
    end
  end
  table.sort(out)
  return out
end

local function fixture_facts(key, e)
  local fact = {key = key, name = e.name, type = e.type, x = e.position.x, y = e.position.y,
    network = e.electric_network_id, wires = dst.wire_facts(e)}
  if e.type == 'assembling-machine' or e.type == 'inserter' or e.type == 'accumulator' then
    fact.supplied_by = supply_networks(e)
  end
  if e.type == 'inserter' then
    fact.use_filters = e.use_filters
    fact.filter_mode = e.inserter_filter_mode
    fact.stack = e.inserter_stack_size_override
    fact.filters = {}
    for i = 1, e.filter_slot_count do
      local filter = e.get_filter(i)
      if filter then fact.filters[#fact.filters + 1] = type(filter) == 'table' and filter.name or filter end
    end
    local cb = e.get_control_behavior()
    fact.circuit_modes = {}
    if cb then
      for _, mode in ipairs{'circuit_enable_disable', 'circuit_set_filters', 'circuit_read_hand_contents',
        'circuit_set_stack_size', 'connect_to_logistic_network'} do
        if read(cb, mode) then fact.circuit_modes[#fact.circuit_modes + 1] = mode end
      end
    end
  elseif e.type == 'container' or e.type == 'logistic-container' then
    local inventory = e.get_inventory(defines.inventory.chest)
    fact.bar, fact.slots = inventory.get_bar(), #inventory
  elseif e.type == 'assembling-machine' then
    fact.modules = e.get_module_inventory().get_item_count()
  elseif e.type == 'electric-energy-interface' then
    fact.power_production, fact.buffer = e.power_production, e.electric_buffer_size
  elseif e.type == 'train-stop' then
    fact.backer_name, fact.trains_limit, fact.priority = e.backer_name, e.trains_limit, read(e, 'train_stop_priority')
    local cb = e.get_control_behavior()
    fact.circuit_modes = {}
    if cb then
      for _, mode in ipairs{'circuit_enable_disable', 'set_trains_limit', 'set_priority', 'connect_to_logistic_network'} do
        if read(cb, mode) then fact.circuit_modes[#fact.circuit_modes + 1] = mode end
      end
    end
  end
  if key == 'request' then
    local point = e.get_logistic_point(defines.logistic_member_index.logistic_container)
    fact.trash_not_requested = point.trash_not_requested
    fact.sections = {}
    for i = 1, point.sections_count do
      local section = point.get_section(i)
      local slots = {}
      for j = 1, section.filters_count do
        local slot = section.get_slot(j)
        slots[#slots + 1] = {slot.value and slot.value.name or false, slot.min or false, slot.max or false}
      end
      fact.sections[#fact.sections + 1] = {active = section.active, multiplier = section.multiplier,
        group = section.group or '', slots = slots}
    end
  end
  return fact
end

local function inspect()
  local f, keys, missing, stock = resolve()
  local fixtures = {}
  for key, e in pairs(f) do if key ~= 'wagon' then fixtures[key] = fixture_facts(key, e) end end
  local shuttle = {cars = {}}
  for _, e in ipairs(stock) do
    shuttle.cars[#shuttle.cars + 1] = {type = e.type, train = e.train.id, carriages = #e.train.carriages}
  end
  if f.wagon then
    shuttle.wagon_bar = f.wagon.get_inventory(defines.inventory.cargo_wagon).get_bar()
    local schedule = f.wagon.train.schedule
    shuttle.records = {}
    for _, record in ipairs(schedule and schedule.records or {}) do
      local waits = {}
      for _, w in ipairs(record.wait_conditions or {}) do waits[#waits + 1] = {type = w.type, ticks = w.ticks or false} end
      shuttle.records[#shuttle.records + 1] = {station = record.station or false, waits = waits}
    end
  end
  local p = game.players[1]
  local scan, carried = {}, {}
  for _, s in pairs(game.surfaces) do
    for _, e in pairs(s.find_entities()) do
      if not keys[e.unit_number] and not (p and e == p.character) then
        local id = table.concat({s.index, e.force.name, e.type, e.name}, '|')
        scan[id] = (scan[id] or 0) + 1
      end
      if e.type == 'character-corpse' then contents(e.get_inventory(defines.inventory.character_corpse), carried) end
    end
  end
  if p then
    contents(p.get_inventory(defines.inventory.character_main), carried)
    contents(p.get_inventory(defines.inventory.character_trash), carried)
  end
  local cursor = p and read(p, 'cursor_stack')
  if cursor and cursor.valid_for_read then carried[cursor.name] = (carried[cursor.name] or 0) + cursor.count end
  local panels = {}
  for _, e in pairs(game.surfaces[1].find_entities_filtered{name = 'display-panel'}) do
    local texts = {}
    for _, m in ipairs(e.get_or_create_control_behavior().messages or {}) do texts[#texts + 1] = m.text or '' end
    panels[#panels + 1] = {unit = e.unit_number, x = e.position.x, y = e.position.y, texts = texts}
  end
  local wire_ids = {}
  for name, id in pairs(defines.wire_connector_id) do wire_ids[name] = id end
  return {
    kind = 'inspect', tick = game.tick, loaded_tick = storage.loaded_tick,
    plant_interface = remote.interfaces.plant ~= nil and remote.interfaces.plant.configure == true
      and remote.interfaces.plant.shift_event == true,
    actor = dst.actor_audit{expected_seats = 1, denied_actions = DENIED},
    missing_fixtures = missing, fixtures = fixtures, shuttle = shuttle, scan = scan, carried = carried, panels = panels,
    robots_docked = f.port and f.port.get_inventory(defines.inventory.roboport_robot).get_item_count('logistic-robot') or 0,
    wire_ids = wire_ids,
  }
end

local function edge(list, k, value)
  local last = list[#list]
  if not last or last[2] ~= value then list[#list + 1] = {k, value} end
end

local function panel_state(p)
  local icon = p.display_panel_icon
  return (p.display_panel_text or '') .. '|' .. (icon and ((icon.type or 'item') .. ':' .. icon.name) or '')
end

local function stock_of(f, name)
  local n = f.request.get_item_count(name)
  for i = 1, 3 do n = n + f['stock' .. i].get_item_count(name) + f['returnstock' .. i].get_item_count(name) end
  return n
end

local function reset_audit(f)
  local audit = {product_stock = 0, held_products = 0, net_produced = {}}
  local stats = storage.stats
  for _, name in ipairs(PRODUCTS) do
    audit.net_produced[name] = stats.get_input_count(name) - stats.get_output_count(name)
    for key, e in pairs(f) do
      audit.product_stock = audit.product_stock + e.get_item_count(name)
      if e.type == 'inserter' and e.held_stack.valid_for_read and e.held_stack.name == name then
        audit.held_products = audit.held_products + e.held_stack.count
      end
    end
  end
  return audit
end

local function on_shift(event)
  local t = storage.trace
  if not t or storage.written then return end
  local f, stats = storage.f, storage.stats
  if event.kind == 'before_receipt' then
    storage.k = storage.k + 1
    for _, name in ipairs(PRODUCTS) do
      edge(t.produced[name], storage.k, stats.get_input_count(name))
      edge(t.consumed[name], storage.k, stats.get_output_count(name))
    end
    return
  end
  if event.kind ~= 'tick' then return end
  local k = storage.k
  local receipt = f.receipt.get_item_count('iron-stick')
  local arrived = receipt
  for i = 1, 4 do arrived = math.max(arrived, f['manifest' .. i].get_item_count('iron-stick')) end
  edge(t.receipt, k, receipt)
  edge(t.arrived, k, arrived)
  edge(t.energy, k, math.floor(f.bank.energy))
  edge(t.heartbeat, k, f.north.get_stopped_train() ~= nil)
  edge(t.wood, k, f.reserve.get_item_count('wood'))
  edge(t.coal, k, f.stock1.get_item_count('coal') + f.stock2.get_item_count('coal') + f.stock3.get_item_count('coal'))
  for unit, p in pairs(storage.panels) do edge(t.panels[unit], k, p.valid and panel_state(p) or 'invalid|') end
  if k >= world.case.duration then
    t.final = {produced = {}, consumed = {}, stock = {}, recipes = {}}
    for _, name in ipairs(PRODUCTS) do
      t.final.produced[name] = stats.get_input_count(name)
      t.final.consumed[name] = stats.get_output_count(name)
      t.final.stock[name] = stock_of(f, name)
    end
    for i = 1, 3 do
      local recipe = f['machine' .. i].get_recipe()
      t.final.recipes[i] = recipe and recipe.name or ''
    end
    t.ticks_observed = k
    dst.write_trace(world.id, t, input.source_sha256)
    storage.written = true
  end
end

local function park_shuttle(f)
  remote.call('plant', 'configure', {duration = 1000000000, orders = {}, events = {}})
  local train = f.wagon.train
  train.manual_mode = true
  train.speed = 0
  train.manual_mode = false
  train.go_to_station(1)
  storage.parking = true
end

local function parked(f)
  local train = f.wagon.train
  return train.state == defines.train_state.wait_station and train.station == f.north
end

local function begin_case()
  local f = storage.f
  storage.parking = false
  storage.stats = game.forces.player.get_item_production_statistics(game.surfaces[1])
  storage.panels = {}
  local panels = {}
  for _, p in pairs(game.surfaces[1].find_entities_filtered{name = 'display-panel'}) do
    storage.panels[tostring(p.unit_number)] = p
    panels[tostring(p.unit_number)] = {}
  end
  script.on_event(remote.call('plant', 'shift_event'), on_shift)
  remote.call('plant', 'configure', world.case)
  local trace = {kind = 'case', case_id = world.id, parked_after = game.tick - storage.first_tick,
    shuttle = {x = f.wagon.position.x, y = f.wagon.position.y, speed = f.wagon.train.speed},
    capacity = f.bank.electric_buffer_size, audit = reset_audit(f),
    produced = {}, consumed = {}, receipt = {}, arrived = {}, energy = {}, heartbeat = {}, wood = {}, coal = {},
    panels = panels}
  for _, name in ipairs(PRODUCTS) do trace.produced[name], trace.consumed[name] = {}, {} end
  storage.k = 0
  storage.trace = trace
end

local function tick()
  if storage.written then return end
  if not storage.first_tick then
    storage.first_tick = game.tick
    if world.kind == 'inspect' then
      dst.write_trace(world.id, inspect(), input.source_sha256)
      storage.written = true
      return
    end
    local f, _, missing = resolve()
    assert(#missing == 0, 'missing fixtures: ' .. table.concat(missing, ','))
    storage.f = f
    park_shuttle(f)
  end
  if storage.parking and parked(storage.f) then begin_case() end
  if game.tick - storage.first_tick >= input.ticks - 1 then
    dst.write_incomplete_trace(world.id, 'tick budget exhausted at elapsed ' .. tostring(storage.k), {}, input.source_sha256)
    storage.written = true
  end
end

script.on_init(function() storage.loaded_tick = game.tick end)
script.on_configuration_changed(function() storage.loaded_tick = storage.loaded_tick or game.tick end)
script.on_event(defines.events.on_tick, tick)
