local Rail=require("rail")
local Plant=require("plant")
local Shift=require("shift")
local Permissions=require("permissions")

local kit={
  ["transport-belt"]=293,["underground-belt"]=26,["splitter"]=6,
  ["burner-inserter"]=5,["fast-inserter"]=6,["medium-electric-pole"]=14,
  ["pipe"]=5,["pipe-to-ground"]=4,["pump"]=2,
  ["gun-turret"]=3,["firearm-magazine"]=40,["stone-wall"]=14,["repair-pack"]=3,
  ["rail"]=1,["rail-signal"]=2,
}

local bridge_specs={
  {"radar",21.5,-5.5},
  {"radar",24.5,-17.5},
  {"medium-electric-pole",22.5,-7.5},
}

local function protect(e)
  if e.type=="resource" then return {entity=e,name=e.name} end
  local v={entity=e,name=e.name,x=e.position.x,y=e.position.y,direction=e.direction,force=e.force.index}
  if e.type=="assembling-machine" then v.recipe=e.get_recipe().name end
  if e.type=="inserter" and e.use_filters then v.filter=e.get_filter(1).name end
  if e.type=="container" then v.bar=e.get_inventory(defines.inventory.chest).get_bar() end
  if e.type=="train-stop" then v.stop=e.backer_name end
  return v
end

local function map(s)
  local settings=s.map_gen_settings
  settings.width=320
  settings.height=160
  settings.seed=177
  settings.water=0
  settings.cliff_settings={cliff_elevation_0=0,cliff_elevation_interval=0}
  settings.autoplace_settings={
    entity={treat_missing_as_default=false,settings={}},
    decorative={treat_missing_as_default=false,settings={}},
  }
  s.map_gen_settings=settings
  s.request_to_generate_chunks({0,0},5)
  s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities()) do e.destroy() end
  local tiles={}
  for x=-155,155 do for y=-68,68 do
    tiles[#tiles+1]={name="lab-dark-1",position={x,y}}
  end end
  s.set_tiles(tiles)
  s.destroy_decoratives{}
  s.always_day=true
  game.map_settings.enemy_expansion.enabled=false
  game.map_settings.pollution.enabled=false
  game.map_settings.enemy_evolution.enabled=false
end

local function label(force,s,x,y,text,icon)
  force.add_chart_tag(s,{position={x,y},text=text,icon=icon and {type="item",name=icon}})
end

local function snapshot_stocks(f)
  local stocks={}
  local seen={}
  local function record(e)
    if not e or not e.valid or not e.unit_number or seen[e.unit_number] then return end
    seen[e.unit_number]=true
    if e.type~="container" and e.type~="boiler" and e.type~="locomotive" and e.type~="inserter" then return end
    local id = (e.type=="container") and defines.inventory.chest or defines.inventory.fuel
    local inv = e.get_inventory(id)
    if inv then
      local contents=inv.get_contents()
      if #contents>0 then
        local items={}
        for _,st in ipairs(contents) do items[#items+1]={name=st.name,count=st.count} end
        stocks[#stocks+1]={entity=e,inv_id=id,items=items}
      end
    end
  end
  for _,v in ipairs(f.fixed) do record(v.entity) end
  for _,e in ipairs(f.rail.locomotives) do record(e) end
  return stocks
end

local function set_site_active(f,active)
  for _,feeders in pairs(f.rail.feeders) do for _,e in ipairs(feeders) do if e.valid then e.active=active end end end
  for _,e in ipairs(f.plant.wells) do if e.valid then e.active=active end end
  for _,e in ipairs(f.plant.boiler_intakes) do if e.valid then e.active=active end end
  if f.plant.startup_intake and f.plant.startup_intake.valid then f.plant.startup_intake.active=active end
end

local function reset_world(f)
  local s=f.surface
  for _,e in ipairs(s.find_entities_filtered{force="enemy",type="unit"}) do e.destroy() end
  for i,v in ipairs(bridge_specs) do
    local target=f.bridge[i]
    if not target or not target.valid then
      local spec={name=v[1],position={v[2],v[3]},force="player"}
      if s.can_place_entity(spec) then
        target=assert(s.create_entity(spec),v[1])
        target.minable=false
        target.operable=false
        target.rotatable=false
        if target.type=="radar" then target.active=false end
        f.bridge[i]=target
      end
    end
    if target and target.valid then target.health=target.max_health end
  end
  for _,e in ipairs(s.find_entities_filtered{force="player"}) do
    if e.valid and e.is_entity_with_health then e.health=e.max_health end
  end
  for _,e in ipairs(s.find_entities_filtered{type={"transport-belt","underground-belt","splitter"}}) do
    for i=1,e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
  end
  for _,e in ipairs(s.find_entities_filtered{type="inserter"}) do
    if e.held_stack.valid_for_read then e.held_stack.clear() end
    local finv=e.get_fuel_inventory()
    if finv then finv.clear() end
  end
  for _,e in ipairs(s.find_entities_filtered{type={
    "pipe","pipe-to-ground","storage-tank","pump","boiler","steam-engine",
    "oil-refinery","chemical-plant","assembling-machine","offshore-pump","mining-drill"
  }}) do
    if e.fluidbox then
      for i=1,#e.fluidbox do e.fluidbox[i]=nil end
    end
  end
  local clear_invs={
    defines.inventory.chest,
    defines.inventory.fuel,
    defines.inventory.burnt_result,
    defines.inventory.assembling_machine_input,
    defines.inventory.assembling_machine_output,
    defines.inventory.cargo_wagon,
  }
  for _,e in ipairs(s.find_entities_filtered{type={"container","assembling-machine","boiler","cargo-wagon","locomotive"}}) do
    if e.type=="assembling-machine" then e.crafting_progress=0 end
    for _,id in ipairs(clear_invs) do
      local inv=e.get_inventory(id)
      if inv then inv.clear() end
    end
  end
  for _,v in ipairs(f.fixed) do
    if v.entity and v.entity.valid and v.entity.type=="resource" and v.name=="crude-oil" then
      v.entity.amount=620000
    end
  end
  for _,e in ipairs(f.plant.customers) do if e.valid then e.energy=0 end end
  for _,rec in ipairs(f.initial_stocks or {}) do
    if rec.entity and rec.entity.valid then
      local inv=rec.entity.get_inventory(rec.inv_id)
      if inv then
        for _,st in ipairs(rec.items) do inv.insert{name=st.name,count=st.count} end
      end
    end
  end
end

script.on_init(function()
  assert(script.active_mods.base=="2.0.77")
  local force=game.forces.player
  force.character_build_distance_bonus=26
  force.character_reach_distance_bonus=26
  for _,recipe in ipairs{"basic-oil-processing","plastic-bar","sulfur","sulfuric-acid",
    "battery","solid-fuel-from-petroleum-gas","firearm-magazine"} do
    force.recipes[recipe].enabled=true
  end
  local s=game.surfaces[1]
  map(s)
  local f={surface=s,rail=Rail.build(s),plant=Plant.build(s),nests=Shift.build(s),fixed={},bridge={},kit=kit}
  for _,v in ipairs(bridge_specs) do
    local target=assert(s.create_entity{name=v[1],position={v[2],v[3]},force="player"})
    target.minable=false
    target.operable=false
    target.rotatable=false
    if target.type=="radar" then target.active=false end
    f.bridge[#f.bridge+1]=target
  end
  for _,entities in ipairs{f.rail.fixed,f.plant.fixed} do
    for _,e in ipairs(entities) do f.fixed[#f.fixed+1]=protect(e) end
  end
  for _,e in pairs(f.nests) do f.fixed[#f.fixed+1]=protect(e) end
  f.initial_stocks=snapshot_stocks(f)
  force.chart(s,{{-100,-54},{147,42}})
  label(force,s,-81,-26,"West freight: coal and mixed plates","locomotive")
  label(force,s,21,-21,"Bridge head / defense","gun-turret")
  label(force,s,60,-3,"East receiving: coal / iron / copper","cargo-wagon")
  label(force,s,87,13,"Coal-fired power and plant feed","boiler")
  label(force,s,110,5,"Shared petroleum header","chemical-plant")
  label(force,s,118,25,"Battery and acid dispatch","battery")
  storage.world=f
  storage.commissioned=false
  storage.rehearsal_stopped=false
  set_site_active(f,false)
end)

script.on_event(defines.events.on_player_created,function(event)
  local p=game.get_player(event.player_index)
  Permissions.apply(p)
  p.cheat_mode=false
  local f=storage.world
  if event.player_index~=1 or f.player_issued then
    p.clear_cursor()
    p.clear_items_inside()
    p.set_controller{type=defines.controllers.spectator}
    return
  end
  p.teleport({68,-3})
  p.zoom=.75
  p.clear_items_inside()
  for name,n in pairs(kit) do assert(p.insert{name=name,count=n}==n) end
  for i,name in ipairs{"transport-belt","underground-belt","splitter","burner-inserter","fast-inserter",
    "medium-electric-pole","pipe","pipe-to-ground","pump","gun-turret"} do p.set_quick_bar_slot(i,name) end
  p.gui.top.add{type="button",name="chem_restart_demo",caption="Run / Restart demo"}
  f.player_issued=true
end)

local function start_run(phases,repeat_shift,do_reset)
  local f=storage.world
  if do_reset~=false then reset_world(f) end
  storage.commissioned=true
  storage.rehearsal_stopped=false
  Shift.apply_phase(f,phases and phases[1])
  return Shift.start(phases,repeat_shift)
end

script.on_event(defines.events.on_gui_click,function(event)
  if event.element and event.element.valid and event.element.name=="chem_restart_demo" then
    start_run(nil,true,true)
    game.print("Practice shift started from clean initial state.")
  end
end)

script.on_nth_tick(30,function(event)
  if not storage.commissioned or storage.rehearsal_stopped then return end
  Shift.tick(storage.world,event.tick)
end)

remote.add_interface("blackstart",{
  start=function(phases)
    return start_run(phases,false,true)
  end,
  permissions=function(index) return Permissions.valid(game.get_player(index)) end,
})

remote.add_interface("dst_world",{
  inspect=function()
    local f=storage.world
    local bridge_alive=0
    for _,e in ipairs(f.bridge or {}) do if e and e.valid then bridge_alive=bridge_alive+1 end end
    return {
      schema_version="v2",
      commissioned=storage.commissioned==true,
      rehearsal_stopped=storage.rehearsal_stopped==true,
      bridge_alive=bridge_alive,
    }
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    return true
  end,
  reset_shift=function()
    local f=storage.world
    storage.commissioned=false
    storage.rehearsal_stopped=true
    storage.shift=nil
    reset_world(f)
    set_site_active(f,false)
    return {ok=true}
  end,
  start_shift=function(opts)
    opts=opts or {}
    local start_tick=start_run(opts.phases,false,opts.reset)
    return {ok=true,start_tick=start_tick}
  end,
})
