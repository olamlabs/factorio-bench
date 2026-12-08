local factory = require('factory')
local fixtures = require('fixtures')
local locals = require('locals')
local permissions = require('permissions')
local rail = require('rail')
local steam = require('steam')
local handling = require('handling')

local kit = {
  rail=6, ['rail-signal']=3, ['rail-chain-signal']=3, substation=2,
  ['fast-transport-belt']=4, ['fast-underground-belt']=12,
  ['transport-belt']=9, ['underground-belt']=10, splitter=1,
  ['bulk-inserter']=10, ['burner-inserter']=5
}

local function profile(world, radars, copper)
  steam.load(world.steam,radars)
  factory.set_surge(world.factory,copper)
end

local function set_quiet(world, quiet)
  local active = not quiet
  for _, e in ipairs(world.iron_drills or {}) do if e.valid then e.active = active end end
  for _, e in ipairs(world.steam.drills or {}) do if e.valid then e.active = active end end
  for _, e in ipairs(world.steam.boilers or {}) do if e.valid then e.active = active end end
  for _, e in ipairs(world.steam.burners or {}) do if e.valid then e.active = active end end
  if world.reserve then
    if world.reserve.boiler and world.reserve.boiler.valid then world.reserve.boiler.active = active end
    if world.reserve.burner and world.reserve.burner.valid then world.reserve.burner.active = active end
  end
  profile(world, quiet and 0 or 2, false)
end

local function is_fleet_idle(world)
  for _, rec in ipairs(world.rail.trains) do
    if rec.active then return false end
  end
  return true
end

local function snapshot_initial(world)
  local stocks, fluids, energies, burners, fresh_burner = {}, {}, {}, {}, {}
  local seen_seg = {}
  for _, entry in ipairs(world.fixed) do
    local e = entry.entity
    if e and e.valid then
      if e.type == 'container' or e.type == 'boiler' or e.type == 'locomotive' or e.type == 'inserter' then
        local id = (e.type == 'container') and defines.inventory.chest or defines.inventory.fuel
        local inv = e.get_inventory(id)
        if inv then
          local contents = inv.get_contents()
          if #contents > 0 then
            local items = {}
            for _, st in ipairs(contents) do items[#items+1] = {name=st.name, count=st.count} end
            stocks[#stocks+1] = {entity=e, inv_id=id, items=items}
          end
        end
      end
      if e.type == 'storage-tank' and e.fluidbox then
        local seg = e.fluidbox.get_fluid_segment_id(1)
        if seg and not seen_seg[seg] then
          seen_seg[seg] = true
          local contents = e.fluidbox.get_fluid_segment_contents(1) or {}
          for fname, famount in pairs(contents) do
            if famount > 0 then
              fluids[#fluids+1] = {entity=e, fluid={name=fname, amount=famount}}
            end
          end
        end
      end
      if e.type == 'accumulator' then
        energies[#energies+1] = {entity=e, energy=e.energy}
      end
      if e.burner then
        local burning = e.burner.currently_burning
        local state = {name=burning and burning.name.name, quality=burning and burning.quality.name,
          remaining=e.burner.remaining_burning_fuel}
        burners[#burners+1] = {entity=e, state=state}
        fresh_burner[e.name] = fresh_burner[e.name] or state
      end
    end
  end
  return {stocks=stocks, fluids=fluids, energies=energies, burners=burners, fresh_burner=fresh_burner}
end

local function reset_world(world)
  local surface = game.surfaces[1]
  for _, e in ipairs(surface.find_entities_filtered{type={'transport-belt','underground-belt','splitter'}}) do
    for i = 1, e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
  end
  for _, e in ipairs(surface.find_entities_filtered{type='inserter'}) do
    if e.held_stack.valid_for_read then e.held_stack.clear() end
    local finv = e.get_fuel_inventory()
    if finv then finv.clear() end
  end
  for _, e in ipairs(surface.find_entities_filtered{type={
    'pipe','pipe-to-ground','storage-tank','boiler','steam-engine','assembling-machine','rocket-silo'
  }}) do
    if e.fluidbox then
      for i = 1, #e.fluidbox do e.fluidbox[i] = nil end
    end
  end
  local clear_invs = {
    defines.inventory.chest,
    defines.inventory.fuel,
    defines.inventory.burnt_result,
    defines.inventory.furnace_source,
    defines.inventory.furnace_result,
    defines.inventory.assembling_machine_input,
    defines.inventory.assembling_machine_output,
    defines.inventory.rocket_silo_rocket,
    defines.inventory.cargo_wagon,
  }
  for _, e in ipairs(surface.find_entities_filtered{type={
    'container','furnace','assembling-machine','rocket-silo','boiler','cargo-wagon','locomotive'
  }}) do
    if e.type == 'furnace' or e.type == 'assembling-machine' or e.type == 'rocket-silo' then
      e.crafting_progress = 0
    end
    for _, id in ipairs(clear_invs) do
      local inv = e.get_inventory(id)
      if inv then inv.clear() end
    end
  end
  if world.factory and world.factory.silo and world.factory.silo.valid then
    world.factory.silo.rocket_parts = 0
  end
  local init = world.initial
  if init then
    for _, rec in ipairs(init.stocks) do
      if rec.entity and rec.entity.valid then
        local inv = rec.entity.get_inventory(rec.inv_id)
        if inv then
          for _, st in ipairs(rec.items) do inv.insert{name=st.name, count=st.count} end
        end
      end
    end
    for _, rec in ipairs(init.fluids) do
      if rec.entity and rec.entity.valid then rec.entity.insert_fluid(rec.fluid) end
    end
    for _, rec in ipairs(init.energies) do
      if rec.entity and rec.entity.valid then rec.entity.energy = rec.energy end
    end
    local initial_burner = {}
    for _, rec in ipairs(init.burners) do
      if rec.entity.valid then initial_burner[rec.entity.unit_number] = rec.state end
    end
    for _, e in ipairs(surface.find_entities_filtered{type={'boiler','inserter','locomotive'}}) do
      local state = e.burner and (initial_burner[e.unit_number] or init.fresh_burner[e.name])
      if state then
        e.burner.currently_burning = state.name and {name=state.name, quality=state.quality} or nil
        e.burner.remaining_burning_fuel = state.remaining
      end
    end
  end
  locals.refresh(surface, world.iron_seam, world.iron_drills, 'iron-ore')
  locals.refresh(surface, world.steam.seam, world.steam.drills, 'coal')
  for _, rec in ipairs(world.rail.trains) do
    rec.pending = 0
    if rec.locomotive.valid then
      local train = rec.locomotive.train
      train.speed = 0
      if (not rec.active) or train.station == rec.source then
        rec.active = false
        train.manual_mode = true
      else
        rec.active = true
        train.schedule = {current=2, records={
          {station=rec.destination.backer_name, wait_conditions={{type='empty', compare_type='and'}}},
          {station=rec.source.backer_name, wait_conditions={{type='time', compare_type='and', ticks=100000000}}},
        }}
        train.manual_mode = false
      end
    end
  end
end

local function start_run(live_mode, do_reset)
  local world = storage.live
  if do_reset ~= false then reset_world(world) end
  storage.commissioned = true
  storage.handoff = not live_mode
  storage.commission_tick = game.tick
  set_quiet(world, false)
  profile(world, 2, false)
  if live_mode then
    game.print('Practice shift started from clean initial state.')
  end
end

remote.add_interface('causeway', {
  check=function(offline, ignored_types) return permissions.check(offline) or fixtures.check(storage.live,kit,ignored_types) end,
  check_player=permissions.check,
  observe=function()
    local w = storage.live
    return {fixed=w.fixed,rail=w.rail,iron_seam=w.iron_seam,steam=w.steam,factory=w.factory,
      reserve=w.reserve,connections=w.connections}
  end,
  profile=function(radars,copper) profile(storage.live,radars,copper) end,
  dispatch=function(index) rail.release(storage.live.rail,index) end,
  production=function() return factory.metrics(storage.live.factory) end,
  prepare_shift=function()
    local world = storage.live
    storage.handoff = true
    rail.next_shift(world.rail)
    profile(world,2,false)
  end,
  fleet_idle=function()
    return is_fleet_idle(storage.live)
  end,
  start_shift=function()
    start_run(false, true)
  end
})

remote.add_interface('dst_world', {
  inspect=function()
    local w = storage.live
    return {
      schema_version='v2',
      commissioned=storage.commissioned==true,
      handoff=storage.handoff==true,
      commission_tick=storage.commission_tick,
      fleet_idle=is_fleet_idle(w),
    }
  end,
  stop_rehearsal=function()
    storage.handoff = true
    rail.next_shift(storage.live.rail)
    return true
  end,
  reset_shift=function()
    local world = storage.live
    storage.commissioned = false
    storage.handoff = true
    reset_world(world)
    set_quiet(world, true)
    return {ok=true, fleet_idle=is_fleet_idle(world)}
  end,
  start_shift=function(opts)
    opts = opts or {}
    start_run(false, opts.reset)
    return {ok=true, commissioned=true, fleet_idle=is_fleet_idle(storage.live)}
  end,
})

script.on_init(function()
  local surface = game.surfaces[1]
  local force = game.forces.player
  force.character_reach_distance_bonus = 64
  force.character_build_distance_bonus = 64
  force.character_resource_reach_distance_bonus = 0
  fixtures.prepare(surface)
  permissions.apply()
  local ctx = fixtures.context(surface)
  local world = {fixed=ctx.fixed,resources=ctx.resources,rail=rail.setup(ctx)}
  world.factory = factory.setup(ctx)
  world.iron_seam, world.iron_drills = locals.iron(ctx,world.factory)
  world.steam = steam.build(ctx)
  world.reserve = steam.blackstart(ctx)
  world.connections = handling.setup(ctx,world)
  ctx.label(-47,-4,'SINGLE-TRACK CAUSEWAY')
  fixtures.seal(ctx)
  world.initial = snapshot_initial(world)
  storage.live = world
  storage.commissioned = false
  storage.handoff = false
  set_quiet(world, true)
end)

script.on_event(defines.events.on_player_created,function(event)
  local p = game.get_player(event.player_index)
  p.admin = false
  p.cheat_mode = false
  if event.player_index ~= 1 then
    p.clear_items_inside()
    p.set_controller{type=defines.controllers.spectator}
    return
  end
  p.permission_group = game.permissions.get_group('Default')
  if not p.character then p.create_character() end
  p.teleport({-24,14})
  p.zoom = 0.36
  p.clear_items_inside()
  for name, count in pairs(kit) do p.insert{name=name,count=count} end
  for i, name in ipairs{'rail','rail-signal','rail-chain-signal','substation','fast-transport-belt',
      'fast-underground-belt','bulk-inserter','transport-belt','burner-inserter','underground-belt'} do
    p.set_quick_bar_slot(i,name)
  end
  p.gui.top.add{type='button',name='silo_restart_demo',caption='Run / Restart demo'}
end)

script.on_event(defines.events.on_gui_click,function(event)
  if event.element and event.element.valid and event.element.name == 'silo_restart_demo' then
    start_run(true, true)
  end
end)

script.on_event(defines.events.on_tick,function(event)
  local world = storage.live
  if not world then return end
  if event.tick % 15 == 0 and (storage.commissioned or storage.handoff or not is_fleet_idle(world)) then
    rail.tick(world.rail)
  end
  if not storage.commissioned or storage.handoff then return end
  local t = (event.tick - (storage.commission_tick or 0)) % 21600
  if t == 2400 then rail.release(world.rail,3)
  elseif t == 5400 then
    rail.release(world.rail)
    profile(world,4,false)
    game.print('The outposts have released freight together.')
  elseif t == 9600 then
    rail.release(world.rail)
    profile(world,8,true)
    game.print('Cable export and the radar bank are drawing from the works.')
  elseif t == 13500 or t == 17600 then
    rail.release(world.rail)
  elseif t == 15900 then
    profile(world,2,false)
    game.print('The export load has eased. Local seams do not replenish during this shift.')
  end
end)
