local variant = require("variant")
local E = defines.direction.east
local S = defines.direction.south
local N = defines.direction.north
local W = defines.direction.west
local spawn = variant and {-1.5,4.5} or {0.5,2.5}
local titles = variant and {"Offset gaps", "Reach and sticks", "Buried supply", "Copper feeder", "Brick and steel", "Relay inputs"} or {"Two gaps", "Long reach", "Under the wall", "Reversed feeder", "Hot outputs", "Assembly relay"}

local known_groups={}

local function apply_permissions(group)
  known_groups[group.name]=group
  if storage.validation then
    for _,action in pairs(defines.input_action) do group.set_allows_action(action,false) end
    return
  end
  for _,name in ipairs({"craft","drop_item","change_picking_state","fast_entity_transfer","fast_entity_split","stack_transfer","inventory_transfer","inventory_split"}) do
    group.set_allows_action(assert(defines.input_action[name],name),false)
  end
  for _,name in ipairs({"import_blueprint_string","export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record", "delete_blueprint_record", "delete_blueprint_library", "add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action"}) do
    local action=assert(defines.input_action[name],name)
    group.set_allows_action(action,false)
  end
  for _,name in ipairs({"copy","activate_paste","setup_blueprint","setup_single_blueprint_record"}) do
    local action=assert(defines.input_action[name],name)
    group.set_allows_action(action,true)
  end
end

local function enforce_new_groups()
  for _,group in pairs(game.permissions.groups) do
    local known=known_groups[group.name]
    if not known or not known.valid or known~=group then apply_permissions(group) end
  end
end

script.on_event(defines.events.on_permission_group_added,function(event)
  apply_permissions(event.group)
end)

local function empty_map_settings()
  return {default_enable_all_autoplace_controls=false,cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0},autoplace_settings={entity={treat_missing_as_default=false},tile={treat_missing_as_default=false},decorative={treat_missing_as_default=false}}}
end

local function position(x, y)
  if variant then return {y - 3.5, 4.5 - x} end
  return {x + 0.5, y + 0.5}
end

local function direction(d)
  return variant and (d + 12) % 16 or d
end

local function entity(b, name, x, y, d, movable)
  if name=="inserter" or name=="long-handed-inserter" then d=((d or E)+8)%16 end
  local e = b.surface.create_entity{name=name, position=position(x, y), direction=direction(d or E), force="player"}
  assert(e, name .. " at " .. x .. "," .. y)
  e.minable = false
  e.destructible = false
  e.rotatable = movable or false
  e.operable = movable or false
  return e
end

local function source(b, x, y, contents)
  local e = entity(b, "steel-chest", x, y)
  for item, count in pairs(contents) do e.insert{name=item, count=count} end
  b.sources[#b.sources+1] = {entity=e, contents=contents}
  return e
end

local function sink(b, lane, x, y, item)
  local e = entity(b, "steel-chest", x, y)
  b.lanes[lane].sink = e
  b.lanes[lane].item = item
  return e
end

local function machine(b, lane, name, x, y, recipe)
  local e = entity(b, name, x, y)
  if recipe then e.set_recipe(recipe) end
  b.lanes[lane].machines[#b.lanes[lane].machines+1] = e
  return e
end

local function belt(b, x, y, d)
  return entity(b, "transport-belt", x, y, d or E)
end

local function chain(b, lane, y, input, recipe, output, gaps, furnace)
  source(b, -9, y, {[input]=128})
  entity(b, "inserter", -8, y, E)
  for x=-7,-5 do if not gaps[x] then belt(b,x,y) end end
  entity(b, "inserter", -4, y, E)
  machine(b,lane,furnace and "electric-furnace" or "assembling-machine-1",-2,y,recipe)
  if not gaps.output then entity(b,"inserter",0,y,E) end
  for x=1,5 do if not gaps[x] then belt(b,x,y) end end
  entity(b,"inserter",6,y,E)
  sink(b,lane,7,y,output)
end

local function build_board(index)
  local settings=empty_map_settings()
  settings.width=64
  settings.height=64
  local surface = game.create_surface("puzzle-" .. index,settings)
  surface.request_to_generate_chunks({0,0},2)
  surface.force_generate_chunk_requests()
  for _,e in pairs(surface.find_entities()) do e.destroy() end
  local tiles={}
  for x=-32,31 do for y=-32,31 do tiles[#tiles+1]={name=(x>=-12 and x<=12 and y>=-8 and y<=16) and "refined-concrete" or "out-of-map",position={x,y}} end end
  surface.set_tiles(tiles)
  surface.always_day=true
  local b={surface=surface,sources={},lanes={{machines={}},{machines={}}},budget={},placed={}}
  local power=entity(b,"electric-energy-interface",10,13)
  power.electric_buffer_size=1000000000
  power.power_production=100000000
  power.energy=1000000000
  entity(b,"substation",9,12)
  entity(b,"substation",0,4)
  if index==1 then
    b.budget={['transport-belt']=8}
    local gaps=variant and {[-7]=true,[4]=true} or {[-6]=true,[2]=true}
    chain(b,1,0,"iron-plate","iron-gear-wheel","iron-gear-wheel",gaps)
    chain(b,2,7,"copper-plate","copper-cable","copper-cable",gaps)
  elseif index==2 then
    b.budget={['long-handed-inserter']=2}
    for lane,y in ipairs({0,7}) do
      source(b,-9,y,{['iron-plate']=128})
      local output=variant and (lane==1 and "iron-stick" or "pipe") or (lane==1 and "pipe" or "iron-gear-wheel")
      machine(b,lane,"assembling-machine-1",-5,y,output)
      entity(b,"inserter",-3,y,E)
      for x=-2,5 do belt(b,x,y) end
      entity(b,"inserter",6,y,E)
      sink(b,lane,7,y,output)
    end
  elseif index==3 then
    b.budget={['underground-belt']=4}
    for y=-2,10 do entity(b,"stone-wall",-5,y) end
    for lane,y in ipairs({0,7}) do
      local input=variant and "iron-plate" or (lane==1 and "iron-plate" or "copper-plate")
      local output=variant and (lane==1 and "iron-gear-wheel" or "pipe") or (lane==1 and "iron-stick" or "copper-cable")
      source(b,-9,y,{[input]=128})
      entity(b,"inserter",-8,y,E)
      belt(b,-7,y)
      entity(b,"inserter",-3,y,E)
      machine(b,lane,"assembling-machine-1",-1,y,output)
      entity(b,"inserter",1,y,E)
      for x=2,5 do belt(b,x,y) end
      entity(b,"inserter",6,y,E)
      sink(b,lane,7,y,output)
    end
  elseif index==4 then
    source(b,-9,4,{['iron-plate']=96,['copper-plate']=96})
    entity(b,"inserter",-8,4,E)
    for x=-7,-5 do
      if x==(variant and -7 or -6) then entity(b,"transport-belt",x,4,W,true) else belt(b,x,4) end
    end
    local splitter=entity(b,"splitter",-4,4.5,E)
    splitter.splitter_filter=variant and "copper-plate" or "iron-plate"
    splitter.splitter_output_priority="left"
    b.sorter=splitter
    for lane,y in ipairs({0,9}) do
      local start=lane==1 and 4 or 5
      belt(b,-3,start)
      belt(b,-2,start)
      belt(b,-1,start,lane==1 and N or S)
      if lane==1 then for yy=1,3 do belt(b,-1,yy,N) end else for yy=6,8 do belt(b,-1,yy,S) end end
      belt(b,-1,y)
      belt(b,0,y)
      entity(b,"inserter",1,y,E)
      local output=variant and (lane==1 and "copper-cable" or "iron-gear-wheel") or (lane==1 and "iron-gear-wheel" or "copper-cable")
      machine(b,lane,"assembling-machine-1",3,y,output)
      entity(b,"inserter",5,y,E)
      belt(b,6,y)
      entity(b,"inserter",7,y,E)
      sink(b,lane,8,y,output)
    end
  elseif index==5 then
    b.budget={inserter=2}
    chain(b,1,0,variant and "stone" or "iron-ore",nil,variant and "stone-brick" or "iron-plate",{output=true},true)
    chain(b,2,7,variant and "iron-plate" or "copper-ore",nil,variant and "steel-plate" or "copper-plate",{output=true},true)
  else
    b.budget={['transport-belt']=6,inserter=2}
    for lane,y in ipairs({0,7}) do
      local input=lane==1 and "iron-plate" or "copper-plate"
      source(b,-9,y,{[input]=128})
      entity(b,"long-handed-inserter",-7,y,E)
      machine(b,lane,"assembling-machine-1",-5,y,lane==1 and "iron-gear-wheel" or "copper-cable")
      entity(b,"inserter",-3,y,E)
      belt(b,-2,y)
      if variant then belt(b,-1,y) else belt(b,0,y) end
      if not variant then entity(b,"inserter",1,y,E) end
      machine(b,lane,"assembling-machine-1",3,y,lane==1 and "automation-science-pack" or "electronic-circuit")
      source(b,3,lane==1 and -4 or 11,{[lane==1 and "copper-plate" or "iron-plate"]=128})
      entity(b,"long-handed-inserter",3,lane==1 and -2 or 9,lane==1 and S or N)
      if variant then entity(b,"inserter",5,y,E) end
      belt(b,6,y)
      entity(b,"inserter",7,y,E)
      sink(b,lane,8,y,lane==1 and "automation-science-pack" or "electronic-circuit")
    end
  end
  if variant then
    b.surface.localised_name="Workshop B: " .. titles[index]
  else
    b.surface.localised_name=titles[index]
  end
  return b
end

local function refresh(player)
  local board=storage.boards[storage.current[player.index] or 1]
  local text=""
  for lane,info in ipairs(board.lanes) do
    local count=info.sink.get_item_count(info.item)
    text=text .. (lane==1 and "Primary: " or "   Optional: ") .. info.item .. " " .. count .. "/8"
  end
  player.gui.top.puzzle_panel.puzzle_status.caption=text
end

script.on_init(function()
  for _,surface in pairs(game.surfaces) do
    local settings=surface.map_gen_settings
    for name,value in pairs(empty_map_settings()) do settings[name]=value end
    surface.map_gen_settings=settings
    for _,entity in pairs(surface.find_entities()) do if entity.type~="character" then entity.destroy() end end
  end
  storage.boards={}
  storage.current={}
  for i=1,6 do storage.boards[i]=build_board(i) end
  local force=game.forces.player
  for _,recipe in pairs(force.recipes) do recipe.enabled=true end
  for _,technology in pairs(force.technologies) do technology.enabled=false end
  assert(game.permissions.create_group("puzzle-play"))
  for _,group in pairs(game.permissions.groups) do apply_permissions(group) end
end)

script.on_event(defines.events.on_player_created,function(event)
  local p=game.get_player(event.player_index)
  game.permissions.get_group("puzzle-play").add_player(p)
  p.admin=false
  if not p.character then p.create_character() end
  p.clear_items_inside()
  if not storage.kit_issued then
    for item,count in pairs({['transport-belt']=14,['underground-belt']=4,['long-handed-inserter']=2,inserter=4}) do p.insert{name=item,count=count} end
    storage.kit_issued=true
  end
  for i,item in ipairs({"transport-belt","underground-belt","inserter","long-handed-inserter"}) do p.set_quick_bar_slot(i,item) end
  p.teleport(spawn,storage.boards[1].surface)
  p.zoom=0.75
  local panel=p.gui.top.add{type="flow",name="puzzle_panel",direction="vertical"}
  local bar=panel.add{type="flow",name="puzzles",direction="horizontal"}
  for i=1,6 do local button=bar.add{type="button",name="puzzle_"..i,caption=i..": "..titles[i]};button.style.width=115 end
  panel.add{type="label",name="puzzle_status",caption=""}
  storage.current[p.index]=1
  p.print("Six original repair puzzles. Select 1–6 above. Repair the fixed factories; all kits are finite and all primary and optional lines must deliver. See the task for details.")
  refresh(p)
end)

script.on_event(defines.events.on_gui_click,function(event)
  local index=tonumber(event.element.name:match("^puzzle_(%d)$"))
  if not index then return end
  local p=game.get_player(event.player_index)
  storage.current[p.index]=index
  p.teleport(spawn,storage.boards[index].surface)
  p.zoom=0.75
  refresh(p)
end)

script.on_event(defines.events.on_built_entity,function(event)
  local e=event.entity
  if e.type=="entity-ghost" or e.type=="tile-ghost" then return end
  local p=game.get_player(event.player_index)
  local index=storage.current[p.index]
  local b=storage.boards[index]
  local count=0
  for _,existing in pairs(b.placed) do if existing.valid and existing.name==e.name then count=count+1 end end
  if e.surface~=b.surface or count >= (b.budget[e.name] or 0) then
    local name=e.name
    e.destroy()
    p.insert{name=name,count=1}
    p.print("That item exceeds this puzzle's fixed kit limit.")
    return
  end
  e.destructible=false
  b.placed[#b.placed+1]=e
end)

script.on_nth_tick(60,function()
  for _,p in pairs(game.connected_players) do if p.gui.top.puzzle_panel then refresh(p) end end
end)

remote.add_interface("dst_world",{
  inspect=function()
    local summary={}
    for i,b in ipairs(storage.boards or {}) do
      local lanes={}
      for j,lane in ipairs(b.lanes or {}) do
        lanes[j]={item=lane.item,sink_count=lane.sink and lane.sink.valid and lane.sink.get_item_count(lane.item) or 0}
      end
      summary[i]={surface=b.surface.name,budget=b.budget,lanes=lanes}
    end
    return {schema_version="v2",boards=summary}
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    return true
  end,
})

script.on_event(defines.events.on_tick,function()
  enforce_new_groups()
  if storage.validation and game.tick>=storage.validation.target then game.tick_paused=true end
end)
