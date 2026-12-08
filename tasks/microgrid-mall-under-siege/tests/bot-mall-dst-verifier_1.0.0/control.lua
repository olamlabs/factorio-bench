local dst = require('dst_lib')
local input = dst.read_input()
local world = input.world

local PRODUCTS = {'iron-gear-wheel', 'pipe', 'stone-furnace', 'steel-chest', 'wooden-chest'}
local CREW = {'construction-robot', 'repair-pack', 'piercing-rounds-magazine'}
local DENIED = {
  'import_blueprint_string', 'import_blueprint', 'import_blueprints_filtered', 'open_blueprint_library_gui',
  'open_blueprint_record', 'grab_blueprint_record', 'drop_blueprint_record', 'delete_blueprint_record',
  'delete_blueprint_library', 'reassign_blueprint', 'copy_opened_blueprint', 'copy_large_opened_blueprint',
  'cycle_blueprint_book_forwards', 'cycle_blueprint_book_backwards', 'add_permission_group',
  'delete_permission_group', 'edit_permission_group', 'import_permissions_string', 'admin_action',
  'toggle_map_editor', 'map_editor_action', 'craft',
}
local FIX = {
  board1 = {'constant-combinator', -9.5, -2.5}, board2 = {'constant-combinator', -9.5, 0.5},
  board3 = {'constant-combinator', -9.5, 3.5}, board4 = {'constant-combinator', -9.5, 6.5},
  receipt = {'constant-combinator', -9.5, 10.5}, assembler = {'assembling-machine-3', 4.5, 0.5},
  supply1 = {'steel-chest', 1.5, 0.5}, supply2 = {'steel-chest', 3.5, 3.5}, supply3 = {'steel-chest', 4.5, 3.5},
  supply4 = {'steel-chest', 5.5, 3.5}, dispatch = {'steel-chest', 7.5, 0.5}, trash = {'steel-chest', 4.5, -2.5},
  feed1 = {'fast-inserter', 2.5, 0.5}, feed2 = {'fast-inserter', 3.5, 2.5}, feed3 = {'fast-inserter', 4.5, 2.5},
  feed4 = {'fast-inserter', 5.5, 2.5}, unload = {'fast-inserter', 6.5, 0.5}, purge = {'fast-inserter', 4.5, -1.5},
  switch = {'power-switch', 22, 21}, port = {'roboport', 33, 0},
  turret1 = {'gun-turret', 49, -18}, turret2 = {'gun-turret', 49, -10},
  turret3 = {'gun-turret', 49, 10}, turret4 = {'gun-turret', 49, 18},
}
local TURRETS = {'turret1', 'turret2', 'turret3', 'turret4'}
local BOARDS = {'board1', 'board2', 'board3', 'board4'}
local MALL = {{-16, -25}, {15, 15}}
local SKIP_TYPES = {['character'] = true, ['construction-robot'] = true, ['unit'] = true}

local st

local function surface() return game.surfaces[1] end

local function resolve(key)
  local spec = FIX[key]
  local e = surface().find_entity(spec[1], {spec[2], spec[3]})
  if e and e.valid and not e.minable and e.force.name == 'player' then return e end
  return nil
end

local function walls()
  local out = {}
  for y = -24, 24 do out[#out + 1] = surface().find_entity('stone-wall', {51.5, y + 0.5}) or false end
  return out
end

local function sections(e)
  local b = e.get_control_behavior()
  if not b then return {enabled = false, sections = {}} end
  local out = {enabled = b.enabled, sections = {}}
  for i = 1, b.sections_count do
    local s = b.get_section(i)
    local slots = {}
    for j = 1, s.filters_count do
      local f = s.get_slot(j)
      local v = f.value or {}
      slots[#slots + 1] = {v.type or '', v.name or '', v.quality or '', v.comparator or '', f.min or 0}
    end
    out.sections[#out.sections + 1] = {active = s.active, group = s.group, multiplier = s.multiplier, slots = slots}
  end
  return out
end

local CHAR_INVS = {
  defines.inventory.character_main,
  defines.inventory.character_trash,
  defines.inventory.character_guns,
  defines.inventory.character_ammo,
  defines.inventory.character_armor,
}

local function crew_on_engineer(p, names)
  local out = {}
  local corpses = {}
  for _, s in pairs(game.surfaces) do
    for _, c in pairs(s.find_entities_filtered{type = 'character-corpse'}) do corpses[#corpses + 1] = c end
  end
  for _, name in ipairs(names) do
    local n = 0
    if p.character and p.character.valid then
      for _, inv_id in ipairs(CHAR_INVS) do
        local inv = p.character.get_inventory(inv_id)
        if inv then n = n + inv.get_item_count(name) end
      end
    end
    for _, c in ipairs(corpses) do n = n + c.get_item_count(name) end
    if p.cursor_stack and p.cursor_stack.valid_for_read and p.cursor_stack.name == name then
      n = n + p.cursor_stack.count
    end
    out[name] = n
  end
  return out
end

local function inspect()
  local s = surface()
  local f, missing, fixtures = {}, {}, {}
  for key in pairs(FIX) do
    local e = resolve(key)
    f[key] = e
    if e then
      fixtures[key] = {name = e.name, x = e.position.x, y = e.position.y, direction = e.direction,
        operable = e.operable, rotatable = e.rotatable, destructible = e.destructible,
        quality = e.quality.name, wires = dst.wire_facts(e)}
    else
      missing[#missing + 1] = key
    end
  end
  table.sort(missing)
  local inserters = {}
  for _, key in ipairs({'feed1', 'feed2', 'feed3', 'feed4', 'unload', 'purge'}) do
    local e = f[key]
    if e then
      local filters = {}
      for i = 1, e.filter_slot_count do
        local flt = e.get_filter(i)
        filters[i] = flt and {flt.name or '', flt.quality or '', flt.comparator or ''} or {'', '', ''}
      end
      inserters[key] = {use_filters = e.use_filters, mode = e.inserter_filter_mode,
        stack_override = e.inserter_stack_size_override, filters = filters}
    end
  end
  local chests = {}
  for _, key in ipairs({'supply1', 'supply2', 'supply3', 'supply4', 'dispatch', 'trash'}) do
    local e = f[key]
    if e then
      local inv = e.get_inventory(defines.inventory.chest)
      chests[key] = {bar = inv.get_bar(), size = #inv}
    end
  end
  local signal_boards = {}
  for _, key in ipairs({'board1', 'board2', 'board3', 'board4', 'receipt'}) do
    if f[key] then signal_boards[key] = sections(f[key]) end
  end
  local census, copper = {}, {}
  for _, e in pairs(s.find_entities_filtered{force = 'player'}) do
    if not e.minable and e.type ~= 'character' then
      census[e.name] = (census[e.name] or 0) + 1
      if e.name == 'substation' then
        local c = e.get_wire_connector(defines.wire_connector_id.pole_copper, false)
        for _, link in pairs(c and c.real_connections or {}) do
          local o = link.target.owner
          if o.name == 'substation' and not o.minable then
            copper[#copper + 1] = {e.position.x, e.position.y, o.position.x, o.position.y}
          end
        end
      end
    end
  end
  local built = {}
  for _, sf in pairs(game.surfaces) do
    for _, e in pairs(sf.find_entities()) do
      local force = e.force.name
      if not SKIP_TYPES[e.type] and not (force == 'player' and not e.minable) then
        local quality = ''
        if force == 'player' then quality = e.quality.name end
        local key = table.concat({e.name, e.type, force, quality, sf.name}, '|')
        built[key] = (built[key] or 0) + 1
      end
    end
  end
  local crew = {robots_docked = 0, robots_flying = s.count_entities_filtered{type = 'construction-robot', force = 'player'},
    repair_packs = 0, turret_mags = {}}
  if f.port then
    crew.robots_docked = f.port.get_inventory(defines.inventory.roboport_robot).get_item_count('construction-robot')
    crew.repair_packs = f.port.get_inventory(defines.inventory.roboport_material).get_item_count('repair-pack')
  end
  for _, key in ipairs(TURRETS) do
    crew.turret_mags[key] = f[key] and f[key].get_inventory(defines.inventory.turret_ammo).get_item_count('piercing-rounds-magazine') or -1
  end
  local p = game.get_player(1)
  local dispatch_b = f.dispatch and f.dispatch.get_control_behavior()
  return {
    kind = 'inspect', tick = game.tick, loaded_tick = storage.loaded_tick,
    dst_world = dst.has_world_hook('start_shift') and dst.has_world_hook('stop_rehearsal'),
    world_inspect = dst.world_inspect(false),
    actor = dst.actor_audit{expected_seats = 1, permission_group = 'controller-builder', denied_actions = DENIED},
    missing_fixtures = missing, fixtures = fixtures, inserters = inserters, chests = chests,
    signal_boards = signal_boards, dispatch_reads_contents = dispatch_b ~= nil and dispatch_b.read_contents == true,
    census = census, copper = copper, built = built, crew = crew,
    engineer_products = p and crew_on_engineer(p, PRODUCTS) or {},
    engineer_crew_items = p and crew_on_engineer(p, CREW) or {},
  }
end

local function board_values(e)
  local b = e.get_control_behavior()
  if b.sections_count < 1 then return {0, '', 0} end
  local s = b.get_section(1)
  if s.filters_count < 2 then return {0, '', 0} end
  local id, item = s.get_slot(1), s.get_slot(2)
  return {id.min or 0, item.value and item.value.name or '', item.min or 0}
end

local function receipt_value(e)
  local b = e.get_control_behavior()
  if b.sections_count < 1 or b.get_section(1).filters_count < 1 then return 0 end
  return b.get_section(1).get_slot(1).min or 0
end

local function state()
  local s = surface()
  local out = {made = {}, turrets = 0, port = st.port and st.port.valid or false, wall_count = 0, wall_health = 0,
    robots = s.count_entities_filtered{type = 'construction-robot', force = 'player'}, mall_charge = 0, wall_charge = 0}
  for _, name in ipairs(PRODUCTS) do out.made[name] = st.stats.get_input_count(name) - st.base[name] end
  for _, t in ipairs(st.turrets) do if t and t.valid then out.turrets = out.turrets + 1 end end
  for _, w in ipairs(st.walls) do
    if w and w.valid then
      out.wall_count = out.wall_count + 1
      out.wall_health = out.wall_health + w.health / w.max_health
    end
  end
  out.wall_health = out.wall_health / #st.walls
  if out.port then
    out.robots = out.robots + st.port.get_inventory(defines.inventory.roboport_robot).get_item_count('construction-robot')
    out.port_energy = st.port.energy
  end
  for _, a in ipairs(st.accumulators) do
    if a.position.x < 20 then out.mall_charge = out.mall_charge + a.energy else out.wall_charge = out.wall_charge + a.energy end
  end
  out.assembler_powered = st.assembler.energy > 0 and st.assembler.status ~= defines.entity_status.low_power
  out.inside = s.count_entities_filtered{area = MALL, force = 'enemy', type = 'unit'}
  out.enemies = s.count_entities_filtered{force = 'enemy', type = 'unit'}
  out.receipt = receipt_value(st.receipt)
  out.daytime = s.daytime
  return out
end

local function edge(list, k, value)
  local last = list[#list]
  local key = helpers.table_to_json({value})
  if not last or last[3] ~= key then list[#list + 1] = {k, value, key} end
end

local ROLLED = {'wall_count', 'wall_health', 'robots', 'inside', 'enemies', 'mall_charge', 'wall_charge', 'port_energy'}

local function start_shift()
  dst.stop_rehearsal(true)
  dst.start_shift({orders = world.orders, duration = world.duration, fronts = world.fronts}, true)
  local s = surface()
  local turrets = {}
  for _, key in ipairs(TURRETS) do turrets[#turrets + 1] = resolve(key) or false end
  local stats = game.forces.player.get_item_production_statistics(s)
  local base = {}
  for _, name in ipairs(PRODUCTS) do base[name] = stats.get_input_count(name) end
  local boards = {}
  for _, key in ipairs(BOARDS) do boards[#boards + 1] = assert(resolve(key), key) end
  st = {
    stats = stats, base = base, input_start = stats.input_counts, turrets = turrets, walls = walls(),
    port = resolve('port'), assembler = assert(resolve('assembler'), 'assembler'), receipt = assert(resolve('receipt'), 'receipt'),
    dispatch = assert(resolve('dispatch'), 'dispatch'), boards = boards,
    accumulators = s.find_entities_filtered{name = 'accumulator', force = 'player'},
    k = 0, rollups = {}, rolls = {}, edges = {boards = {}, receipt = {}, made = {}, alive = {}, inside = {}, powered = {}},
    receipts = {},
  }
  for _, name in ipairs(ROLLED) do st.rolls[name] = dst.new_rollup() end
  st.initial = state()
end

local function observe()
  local k = st.k
  local now = state()
  local boards = {}
  for _, b in ipairs(st.boards) do boards[#boards + 1] = board_values(b) end
  edge(st.edges.boards, k, boards)
  edge(st.edges.made, k, now.made)
  edge(st.edges.alive, k, {now.turrets, now.port, now.wall_count})
  edge(st.edges.inside, k, now.inside)
  edge(st.edges.powered, k, now.assembler_powered)
  local before = #st.edges.receipt
  edge(st.edges.receipt, k, now.receipt)
  if #st.edges.receipt > before and k > 0 then
    st.receipts[#st.receipts + 1] = {k = k, id = now.receipt, made = now.made,
      dispatch = st.dispatch.get_inventory(defines.inventory.chest).get_contents()}
  end
  for _, name in ipairs(ROLLED) do st.rolls[name]:add(now[name] or 0) end
  if k % 60 == 0 and k > 0 then
    local sec = {k = k}
    for _, name in ipairs(ROLLED) do sec[name] = st.rolls[name]:flush() end
    st.rollups[#st.rollups + 1] = sec
  end
  return now
end

local function strip(list)
  local out = {}
  for _, e in ipairs(list) do out[#out + 1] = {e[1], e[2]} end
  return out
end

local function payload(final)
  local edges = {}
  for name, list in pairs(st.edges) do edges[name] = strip(list) end
  return {kind = 'shift', shift = world.id, orders = world.orders, fronts = world.fronts, duration = world.duration,
    start_tick = storage.first_tick, loaded_tick = storage.loaded_tick, initial = st.initial, final = final,
    input_start = st.input_start, input_end = st.stats.input_counts, edges = edges, receipts = st.receipts,
    rollups_1hz = st.rollups}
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
    start_shift()
    observe()
    return
  end
  st.k = st.k + 1
  local now = observe()
  if st.k >= world.duration then
    dst.write_trace(world.id, payload(now), input.source_sha256)
    storage.written = true
  elseif game.tick - storage.first_tick >= input.ticks - 1 then
    dst.write_incomplete_trace(world.id, 'tick budget exhausted at k=' .. st.k, payload(now), input.source_sha256)
    storage.written = true
  end
end

script.on_init(function() storage.loaded_tick = game.tick end)
script.on_configuration_changed(function() storage.loaded_tick = storage.loaded_tick or game.tick end)
script.on_event(defines.events.on_tick, tick)
