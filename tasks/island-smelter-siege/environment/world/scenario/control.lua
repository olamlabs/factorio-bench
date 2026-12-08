local D = defines.direction
local metal = require("metals")
local oil = require("oil")
local defense = require("defense")
local observer
local live = {
  {period={iron=90,copper=88,steel=249}, load=580000, name="Iron orders", crude=830, raid="south", brood={7,2,1}},
  {period={iron=108,copper=45,steel=195}, load=1570000, name="Copper and steel rush", crude=840, raid="south", brood={12,5,4}},
  {period={iron=97,copper=61,steel=214}, load=1800000, name="Crude main cycling; north lookout", crude=1180, raid="north", brood={15,6,5}},
  {period={iron=82,copper=79,steel=236}, load=2100000, name="Regular crude delivery; customer peak", crude=730, raid="south", brood={15,5,5}},
  {period={iron=103,copper=53,steel=220}, load=1300000, name="Steel recovery and north lookout", crude=900, raid="north", brood={12,4,3}},
}

local function context(q,s,force)
  local ctx={surface=s,force=force}
  function ctx.put(name,x,y,direction,options)
    options=options or {}
    local spec={name=name,position={x,y},direction=direction,force=options.force or force,type=options.type}
    assert(s.can_place_entity(spec),name.." blocked at "..x..","..y)
    local e=assert(s.create_entity(spec))
    if options.fixed~=false then
      e.minable=false
      e.destructible=options.destructible==true
      e.rotatable=false
      e.operable=options.operable==true
      if e.unit_number then q.fixed_ids[e.unit_number]=true end
      if options.destructible~=true then q.fixed[#q.fixed+1]=e end
    end
    return e
  end
  function ctx.tag(x,y,text,item)
    force.add_chart_tag(s,{position={x,y},text=text,icon=item and {type=prototypes.item[item] and "item" or "fluid",name=item}})
  end
  return ctx
end

local function lay_terrain(s)
  local gen=s.map_gen_settings
  gen.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  gen.cliff_settings={cliff_elevation_0=1024,cliff_elevation_interval=0}
  s.map_gen_settings=gen
  s.request_to_generate_chunks({0,0},3)
  s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities()) do e.destroy() end
  s.destroy_decoratives{}
  local tiles={}
  for x=-96,95 do
    for y=-96,95 do
      local mainland=x>=-55 and x<=-18 and y>=-22 and y<=23
      local headland=x>=-49 and x<=-31 and y>=-39 and y<=37
      local island=x>=0 and x<=55 and y>=-39 and y<=37
      local bridge=x>=-17 and x<=-1 and ((y>=-13 and y<=-5) or (y>=8 and y<=16))
      local dock=x>=49 and x<=54 and ((y>=23 and y<=29) or (y>=-38 and y<=-34))
      local notch=island and ((x<4 and y>=-24 and y<=-14) or (x<4 and y>=21 and y<=27) or dock)
      local tile=(mainland or headland or island or bridge) and not notch
      tiles[#tiles+1]={name=tile and (bridge and "refined-concrete" or "concrete") or "deepwater",position={x,y}}
    end
  end
  s.set_tiles(tiles)
  s.freeze_daytime=true
  s.daytime=0
  s.peaceful_mode=false
end

local function apply(q,profile)
  q.profile=profile
  q.profile_tick=game.tick
  q.customer.power_usage=profile.load/60
  for _,dock in pairs(q.metals.dispatch) do dock.first_batch=dock.consumer.products_finished end
end

script.on_init(function()
  local q={fixed={},fixed_ids={},kit={}}
  storage.siege=q
  local s=game.surfaces[1]
  local force=game.forces.player
  lay_terrain(s)
  for _,name in ipairs({"steel-processing","oil-processing","advanced-oil-processing","circuit-network",
                        "physical-projectile-damage-1","physical-projectile-damage-2"}) do
    force.technologies[name].researched=true
  end
  local recipes={
    ["iron-plate"]=true,["copper-plate"]=true,["steel-plate"]=true,["firearm-magazine"]=true,
    ["advanced-oil-processing"]=true,["heavy-oil-cracking"]=true,
    ["solid-fuel-from-light-oil"]=true,["solid-fuel-from-petroleum-gas"]=true,
  }
  for _,recipe in pairs(metal.customer_recipes) do recipes[recipe]=true end
  for name,recipe in pairs(force.recipes) do recipe.enabled=recipes[name]==true end
  game.map_settings.enemy_expansion.enabled=false
  local ctx=context(q,s,force)
  for _,module in ipairs({metal,oil,defense}) do
    module.build(ctx,q)
    for item,n in pairs(module.kit) do q.kit[item]=(q.kit[item] or 0)+n end
  end
  q.customer=ctx.put("electric-energy-interface",52.5,-15.5)
  q.customer.power_production=0
  q.customer.electric_buffer_size=45000
  q.customer.energy=0
  ctx.tag(52.5,-15.5,"Contract electricity load")
  force.chart(s,{{-56,-40},{57,39}})
  apply(q,live[1])
end)

script.on_event(defines.events.on_player_created,function(event)
  if event.player_index==1 then return end
  local p=game.get_player(event.player_index)
  p.admin=false
  p.cheat_mode=false
  p.clear_cursor()
  p.clear_items_inside()
  p.set_controller{type=defines.controllers.spectator}
end)

script.on_event(defines.events.on_tick,function()
  if storage.rehearsal_stopped then return end
  local q=storage.siege
  if not q.opened then return end
  local t=game.tick
  if not observer then
    local played=t-q.opened
    local shift=math.floor(played/9400)%#live+1
    if q.shift~=shift then
      q.shift=shift
      apply(q,live[shift])
      game.print("[Long Island Works] "..q.profile.name)
    end
    if played>=9400 and played%9400==5300 then defense.raid(q,q.profile.raid,q.profile.brood) end
  end
  local profile=q.profile
  local elapsed=t-q.profile_tick
  q.oil.intake.disabled_by_script=elapsed%profile.crude>=profile.pulse
  for key,dock in pairs(q.metals.dispatch) do
    local orders=1+math.floor(elapsed/(profile.period[key]*dock.batch))
    dock.consumer.disabled_by_script=dock.consumer.products_finished>=dock.first_batch+orders
  end
  if observer then observer.tick(q) end
end)

for _,profile in ipairs(live) do profile.pulse=3 end

remote.add_interface("siege",{
  verify=function(code)
    storage.rehearsal_stopped=false
    local q=storage.siege
    assert(not observer)
    observer=assert(load(code))()
    return observer.start(q,function(profile) apply(q,profile) end,function(flank,brood) return defense.raid(q,flank,brood) end)
  end
})

remote.add_interface("dst_world",{
  inspect=function()
    return {schema_version="v2",opened=storage.siege and storage.siege.opened,rehearsal_stopped=storage.rehearsal_stopped==true}
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    return true
  end,
})
