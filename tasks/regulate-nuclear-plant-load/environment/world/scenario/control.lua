local allowed = {character=true, ["entity-ghost"]=true, ["small-electric-pole"]=true,
  ["fast-inserter"]=true, ["decider-combinator"]=true, ["arithmetic-combinator"]=true,
  ["constant-combinator"]=true, ["small-lamp"]=true}
local budget={["small-electric-pole"]=24,["fast-inserter"]=2,["decider-combinator"]=4,
  ["arithmetic-combinator"]=4,["constant-combinator"]=2,["small-lamp"]=8}
local tools={["blueprint"]=true,["blueprint-book"]=true,["copy-paste-tool"]=true,
  ["cut-paste-tool"]=true,["deconstruction-planner"]=true,["upgrade-planner"]=true,
  ["red-wire"]=true,["green-wire"]=true,["copper-wire"]=true}

local function ground_fuel()
  local counts={["uranium-fuel-cell"]=0,["depleted-uranium-fuel-cell"]=0}
  local layout={}
  for _,e in pairs(game.surfaces[1].find_entities_filtered{type="item-entity"}) do
    local stack=e.stack
    if stack.valid_for_read and counts[stack.name] then
      counts[stack.name]=counts[stack.name]+stack.count
      layout[#layout+1]={name=stack.name,count=stack.count,quality=stack.quality.name,position=e.position,surface=1,force=e.force.name}
    end
  end
  return counts,layout
end

local function audit(n, opts)
  local counts={}
  local ignored=(opts and opts.ignored_types) or (n.probe and n.probe.ignored_types)
  for _,f in pairs(n.scaffold) do if not f.entity.valid then return "missing scaffold" end end
  if n.probe and n.probe.locked then
    if #game.connected_players~=0 then return "player connected during frozen evaluation" end
    for name,count in pairs(n.probe.inventory) do counts[name]=count end
  elseif opts and opts.extra_inventory then
    for name,count in pairs(opts.extra_inventory) do counts[name]=(counts[name] or 0)+count end
  end
  local fresh=n.fuel.get_item_count("uranium-fuel-cell")+n.reactor.get_fuel_inventory().get_item_count("uranium-fuel-cell")
  local spent=n.spent.get_item_count("depleted-uranium-fuel-cell")+n.reactor.get_burnt_result_inventory().get_item_count("depleted-uranium-fuel-cell")
  if n.reactor.burner.remaining_burning_fuel>0 then fresh=fresh+1 end
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      if e.unit_number and n.scaffold[e.unit_number] then
        local f=n.scaffold[e.unit_number]
        if e.name~=f.name or e.force~=game.forces.player or surface.index~=1 then return "scaffold modified" end
        if e.name=="solar-panel" and e.electric_network_id==n.output.electric_network_id then return "control solar connected to output" end
      elseif ignored and ignored[e.type] and surface.index==1 then
      elseif (e.type=="entity-ghost" or e.type=="tile-ghost" or (e.name=="deconstructible-tile-proxy" and e.type=="deconstructible-tile-proxy")) and e.force==game.forces.player and surface.index==1 then
      elseif e.type=="item-entity" then
        local stack=e.stack
        if surface.index~=1 or (e.force~=game.forces.player and e.force~=game.forces.neutral) or not stack.valid_for_read or stack.quality.name~="normal" then return "invalid ground item" end
        if budget[stack.name] then counts[stack.name]=(counts[stack.name] or 0)+stack.count
        elseif stack.name~="uranium-fuel-cell" and stack.name~="depleted-uranium-fuel-cell" and not tools[stack.name] then return "unexpected ground item: "..stack.name end
      elseif not allowed[e.name] or e.force~=game.forces.player or surface.index~=1 then
        return "unexpected entity: "..e.name
      end
      if budget[e.name] and not (e.unit_number and n.scaffold[e.unit_number]) then counts[e.name]=(counts[e.name] or 0)+1 end
      if e.type=="inserter" and e.held_stack.valid_for_read then
        local stack=e.held_stack
        if stack.quality.name~="normal" then return "unexpected inserter item quality" end
        if budget[stack.name] then counts[stack.name]=(counts[stack.name] or 0)+stack.count
        elseif tools[stack.name] then
        elseif stack.name=="uranium-fuel-cell" then
          if (e.position.x~=-2.5 and e.position.x~=3.5) or e.position.y~=8.5 then return "fresh fuel outside feed inserter" end
          fresh=fresh+stack.count
        elseif stack.name=="depleted-uranium-fuel-cell" then
          if (e.position.x~=-2.5 and e.position.x~=3.5) or e.position.y~=8.5 then return "spent fuel outside extraction inserter" end
          spent=spent+stack.count
        else return "unexpected inserter contents" end
      end
    end
  end
  for _,chest in ipairs{n.fuel,n.spent} do
    for _,stack in pairs(chest.get_inventory(defines.inventory.chest).get_contents()) do
      if stack.quality~="normal" then return "unexpected plant inventory quality" end
      if budget[stack.name] then counts[stack.name]=(counts[stack.name] or 0)+stack.count
      elseif stack.name~="uranium-fuel-cell" and stack.name~="depleted-uranium-fuel-cell" and not tools[stack.name] then return "unexpected plant inventory item" end
    end
  end
  fresh=fresh+n.spent.get_item_count("uranium-fuel-cell")
  spent=spent+n.fuel.get_item_count("depleted-uranium-fuel-cell")
  for _,entry in ipairs{{n.reactor.get_fuel_inventory(),"uranium-fuel-cell"},
    {n.reactor.get_burnt_result_inventory(),"depleted-uranium-fuel-cell"}} do
    for _,stack in pairs(entry[1].get_contents()) do
      if stack.name~=entry[2] or stack.quality~="normal" then return "unexpected plant inventory item" end
    end
  end
  local ground=ground_fuel()
  if fresh+spent+ground["uranium-fuel-cell"]+ground["depleted-uranium-fuel-cell"]~=200 then return "fuel provenance mismatch" end
  if not (n.probe and n.probe.locked) then for _, p in pairs(game.players) do
    local character=p.character or n.characters[p.index]
    if character and character.valid then
      if character.get_item_count("uranium-fuel-cell")>0 or character.get_item_count("depleted-uranium-fuel-cell")>0 then return "hand-stocked fuel" end
      for _,id in ipairs{defines.inventory.character_main,defines.inventory.character_guns,defines.inventory.character_ammo,defines.inventory.character_armor,defines.inventory.character_trash} do
        local inventory=character.get_inventory(id)
        if inventory then for _,stack in pairs(inventory.get_contents()) do
          if budget[stack.name] then counts[stack.name]=(counts[stack.name] or 0)+stack.count
          elseif not tools[stack.name] then return "unexpected inventory item: "..stack.name end
        end end
      end
    end
    if p.cursor_stack and p.cursor_stack.valid_for_read and (p.cursor_stack.name=="uranium-fuel-cell" or p.cursor_stack.name=="depleted-uranium-fuel-cell") then return "cursor fuel" end
    if p.cursor_stack and p.cursor_stack.valid_for_read then
      local stack=p.cursor_stack
      if budget[stack.name] then counts[stack.name]=(counts[stack.name] or 0)+stack.count
      elseif not tools[stack.name] then return "unexpected cursor item: "..stack.name end
    end
  end end
  for name,count in pairs(budget) do if counts[name]~=count then return "construction provenance mismatch: "..name end end
  return nil
end

local function fuel_in_player(event)
  local n=storage.nuclear
  if not n or n.probe then return end
  local p=game.get_player(event.player_index)
  local character=p.character or n.characters[p.index]
  if character and character.valid and (character.get_item_count("uranium-fuel-cell")>0 or character.get_item_count("depleted-uranium-fuel-cell")>0) then n.violation="fuel in player inventory" end
  if p.cursor_stack.valid_for_read and (p.cursor_stack.name=="uranium-fuel-cell" or p.cursor_stack.name=="depleted-uranium-fuel-cell") then n.violation="fuel in player cursor" end
end

local function reset(n)
  local _,layout=ground_fuel()
  if n.probe.dropped_items then layout=n.probe.dropped_items end
  local floor=0
  for _,drop in ipairs(layout) do floor=floor+drop.count end
  for _,e in pairs(game.surfaces[1].find_entities_filtered{type="item-entity"}) do if e.stack.valid_for_read and (e.stack.name=="uranium-fuel-cell" or e.stack.name=="depleted-uranium-fuel-cell") then e.destroy() end end
  for _,drop in ipairs(layout) do assert(game.surfaces[drop.surface].create_entity{name="item-on-ground",position=drop.position,stack={name=drop.name,count=drop.count,quality=drop.quality},force=drop.force}) end
  n.reactor.get_fuel_inventory().clear()
  n.reactor.get_burnt_result_inventory().clear()
  n.reactor.burner.currently_burning=nil
  n.reactor.burner.remaining_burning_fuel=0
  for _,chest in ipairs{n.fuel,n.spent} do for _,name in ipairs{"uranium-fuel-cell","depleted-uranium-fuel-cell"} do chest.remove_item{name=name,count=200} end end
  if floor<200 then n.fuel.insert{name="uranium-fuel-cell",count=200-floor} end
  for _,e in pairs(game.surfaces[1].find_entities_filtered{type="inserter"}) do if e.held_stack.valid_for_read and (e.held_stack.name=="uranium-fuel-cell" or e.held_stack.name=="depleted-uranium-fuel-cell") then e.held_stack.clear() end end
  for _,e in pairs(n.heat) do e.temperature=n.probe.initial_temperatures[n.probe.episode] end
  for _,e in pairs(n.steam) do for i=1,#e.fluidbox do e.fluidbox[i]=nil end end
  n.water_pump.active=true
  n.probe.load.energy=0
  n.probe.load.power_usage=0
  n.probe.load.electric_buffer_size=1
end

script.on_init(function()
  local s=game.surfaces[1]
  s.request_to_generate_chunks({0,0},3)
  s.force_generate_chunk_requests()
end)

script.on_event(defines.events.on_chunk_generated,function(event)
  for _,e in pairs(event.surface.find_entities_filtered{area=event.area}) do
    if e.type~="character" then e.destroy() end
  end
  local tiles={}
  for x=event.area.left_top.x,event.area.right_bottom.x-1 do
    for y=event.area.left_top.y,event.area.right_bottom.y-1 do
      tiles[#tiles+1]={name=(x>=-48 and x<48 and y>=-48 and y<48) and "refined-concrete" or "out-of-map",position={x,y}}
    end
  end
  event.surface.set_tiles(tiles)
end)

script.on_event(defines.events.on_player_main_inventory_changed,fuel_in_player)
script.on_event(defines.events.on_player_cursor_stack_changed,fuel_in_player)

script.on_event(defines.events.on_tick,function()
  local n=storage.nuclear
  if not n then return end
  if game.tick%30==0 and n.probe and n.probe.locked then n.violation=n.violation or audit(n) end
  local t=n.probe
  if not t or t.done then return end
  if t.reset then
    reset(n)
    t.reset=false
    t.elapsed=0
    t.demand=0
    t.result={delivered=0,requested=0,blackout_ticks=0,loaded_ticks=0,spike_delivered=0,spike_requested=0}
  else
    local r=t.result
    if t.demand>0 then
      local delivered=math.min(t.load.energy,t.demand)
      r.delivered=r.delivered+delivered
      r.requested=r.requested+t.demand
      r.loaded_ticks=r.loaded_ticks+1
      if delivered<t.demand*0.99 then r.blackout_ticks=r.blackout_ticks+1 end
      if t.spike then r.spike_delivered=r.spike_delivered+delivered; r.spike_requested=r.spike_requested+t.demand end
    end
    t.elapsed=t.elapsed+1
  end
  local plan=t.plans[t.episode]
  local elapsed=0
  local step
  for _,phase in ipairs(plan) do
    elapsed=elapsed+phase.seconds*60
    if t.elapsed<elapsed then step=phase; break end
  end
  if not step then
    local r=t.result
    r.cells=n.fuel.get_item_count("depleted-uranium-fuel-cell")+n.spent.get_item_count("depleted-uranium-fuel-cell")+n.reactor.get_burnt_result_inventory().get_item_count("depleted-uranium-fuel-cell")
    for _,e in pairs(game.surfaces[1].find_entities_filtered{type="inserter"}) do
      if e.held_stack.valid_for_read and e.held_stack.name=="depleted-uranium-fuel-cell" then r.cells=r.cells+e.held_stack.count end
    end
    if n.reactor.burner.remaining_burning_fuel>0 then r.cells=r.cells+1 end
    r.native_cells=r.cells
    r.ground_fuel=ground_fuel()
    r.spilled_cells=r.ground_fuel["uranium-fuel-cell"]+r.ground_fuel["depleted-uranium-fuel-cell"]
    r.cells=r.cells+r.spilled_cells
    r.ideal=math.ceil(r.requested/8000000000)
    r.energy=r.delivered/math.max(1,r.requested)
    r.reliability=1-r.blackout_ticks/math.max(1,r.loaded_ticks)
    r.spikes=r.spike_delivered/math.max(1,r.spike_requested)
    if r.cells==0 then r.energy=0; r.reliability=0; r.spikes=0 end
    t.results[#t.results+1]=r
    helpers.write_file("nuclear-results.json",helpers.table_to_json(t.results))
    t.episode=t.episode+1
    if not t.plans[t.episode] then
      t.done=true
      n.scaffold[t.load.unit_number]=nil
      t.load.destroy()
      game.speed=1
      game.tick_paused=true
    else t.reset=true end
    return
  end
  t.demand=step.mw*1000000/60
  t.spike=step.spike or false
  n.water_pump.active=not step.water_off
  t.load.electric_buffer_size=math.max(1,t.demand)
  t.load.energy=0
end)

remote.add_interface("nuclear",{audit=function(opts) return audit(storage.nuclear,opts) end,ground=function() return ground_fuel() end,rules=function() return {budget=budget,tools=tools} end})
