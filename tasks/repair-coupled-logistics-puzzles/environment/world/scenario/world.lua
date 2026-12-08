local BOARDS=require("boards")
local LANE=require("lane")
local permissions=require("setup")
local shift=require("shift")
local SURFACE,TEAM,BOARD="belt-routing","team-1","board"
local OUT={west={-1,0},east={1,0},north={0,-1},south={0,1}}
local FACING={[0]={0,-1},[4]={1,0},[8]={0,1},[12]={-1,0}}
local world={}

local function direction(v) for d,f in pairs(FACING) do if f[1]==v[1] and f[2]==v[2] then return d end end end
local function inside(rects,x,y)
  for _,r in ipairs(rects or {}) do if x>=r[1] and y>=r[2] and x<=r[3] and y<=r[4] then return true end end
  return false
end
local function create(surface,spec)
  local e=surface.create_entity(spec)
  assert(e and e.valid,"cannot place "..spec.name.." at "..serpent.line(spec.position))
  return e
end
local function seal(e)
  e.minable_flag=false; e.destructible=false; e.rotatable=false; e.operable=false
  storage.br.fixed[#storage.br.fixed+1]=e
  return e
end

local function port(surface,stage,spec,role)
  local v=OUT[spec.at[1]]; local x,y
  if spec.at[1]=="west" then x,y=0,spec.at[2]
  elseif spec.at[1]=="east" then x,y=stage.width-1,spec.at[2]
  elseif spec.at[1]=="north" then x,y=spec.at[2],0
  else x,y=spec.at[2],stage.height-1 end
  x=x+stage.x; y=y+stage.y
  local row={item=spec.item,mix=spec.mix}
  if role=="input" and spec.mix then
    row.belt=seal(create(surface,{name="transport-belt",position={x+v[1]+0.5,y+v[2]+0.5},direction=direction({-v[1],-v[2]}),force=BOARD}))
  else
    row.chest=seal(create(surface,{name="wooden-chest",position={x+3*v[1]+0.5,y+3*v[2]+0.5},force=BOARD}))
    row.loader=seal(create(surface,{name="loader",position={x+1.5*v[1]+0.5,y+1.5*v[2]+0.5},direction=direction(role=="input" and {-v[1],-v[2]} or v),type=role=="input" and "output" or "input",force=BOARD}))
  end
  rendering.draw_text{text=(spec.mix and "Six-item mix" or "[item="..spec.item.."]").." "..(role=="input" and "IN" or "OUT"),use_rich_text=true,surface=surface,target={x+4.5*v[1]+0.5,y+4.5*v[2]+0.5},color={1,1,1},alignment="center",scale=0.8}
  return row
end

local function initialize_stage(surface,k,stage)
  local tiles={}
  for x=0,stage.width-1 do for y=0,stage.height-1 do
    tiles[#tiles+1]={name=inside(stage.water,x,y) and "water" or "tutorial-grid",position={stage.x+x,stage.y+y}}
  end end
  surface.set_tiles(tiles)
  for _,r in ipairs(stage.walls or {}) do for x=r[1],r[3] do for y=r[2],r[4] do
    seal(create(surface,{name="stone-wall",position={stage.x+x+0.5,stage.y+y+0.5},force=BOARD}))
  end end end
  local ss={inputs={},outputs={}}
  storage.br.world[k]=ss
  for _,p in ipairs(stage.inputs) do ss.inputs[#ss.inputs+1]=port(surface,stage,p,"input") end
  for _,p in ipairs(stage.outputs) do ss.outputs[#ss.outputs+1]=port(surface,stage,p,"output") end
  if stage.lane_cell then
    local cell=LANE.setup(surface,{stage.x,stage.y},game.forces[BOARD],game.forces[TEAM])
    for _,e in ipairs(cell.fixed) do
      storage.br.fixed[#storage.br.fixed+1]=e
      if e.type=="inserter" then
        storage.br.fixed_settings[e.unit_number]={filter=e.get_filter(1),mode=e.inserter_filter_mode,stack=e.inserter_stack_size_override}
      elseif e.type=="assembling-machine" then
        storage.br.fixed_settings[e.unit_number]={recipe=e.get_recipe().name}
      elseif e.type=="splitter" then
        storage.br.fixed_settings[e.unit_number]={filter=e.splitter_filter,input=e.splitter_input_priority,output=e.splitter_output_priority}
      end
    end
  end
  rendering.draw_text{text=k..". "..stage.name,surface=surface,target={stage.x+stage.width/2,stage.y-7},color={1,1,1},alignment="center",scale=1.8}
end

function world.init()
  local nauvis=game.surfaces[1]
  nauvis.map_gen_settings={seed=1,width=1,height=1,default_enable_all_autoplace_controls=false}; nauvis.clear()
  local team,board=game.create_force(TEAM),game.create_force(BOARD)
  team.set_friend(board,true); board.set_friend(team,true); team.set_cease_fire(board,true); board.set_cease_fire(team,true)
  team.friendly_fire=false; team.disable_research(); board.disable_research()
  for _,recipe in pairs(team.recipes) do recipe.enabled=false end
  local s=game.create_surface(SURFACE,{seed=1,width=256,height=256,default_enable_all_autoplace_controls=false,autoplace_settings={entity={treat_missing_as_default=false,settings={}},tile={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}})
  s.generate_with_lab_tiles=true; s.always_day=true
  for x=-128,96,32 do for y=-128,96,32 do s.request_to_generate_chunks({x+16,y+16},0) end end
  s.force_generate_chunk_requests()
  local tiles={}
  for x=-16,119 do for y=-16,119 do tiles[#tiles+1]={name="lab-dark-1",position={x,y}} end end
  s.set_tiles(tiles); team.set_spawn_position({-4,-4},s)
  storage.br={surface=s.index,world={},run={},fixed={},fixed_settings={}}
  storage.br.kit=create(s,{name="steel-chest",position={-5.5,-5.5},force=TEAM})
  storage.br.kit.destructible=false; storage.br.kit.minable_flag=false
  rendering.draw_text{text="Shared kit chest",surface=s,target={-5.5,-7},color={1,1,1}}
  for k,stage in ipairs(BOARDS.stages) do initialize_stage(s,k,stage) end
  for name,count in pairs(BOARDS.kit) do assert(storage.br.kit.insert{name=name,count=count}==count) end
  permissions.apply()
  team.chart(s,{{-16,-16},{120,120}})
  shift.start_live()
end

function world.player(p)
  p.admin=false; p.cheat_mode=false; p.permission_group=game.permissions.get_group("Default")
  if p.index~=1 then
    p.clear_items_inside()
    p.set_controller{type=defines.controllers.spectator}
    return
  end
  if storage.br.character then return end
  if not p.character then p.create_character() end
  p.force=game.forces[TEAM]
  p.teleport(game.surfaces[storage.br.surface].find_non_colliding_position("character",{-4,-4},32,0.5),game.surfaces[storage.br.surface])
  p.clear_items_inside(); p.zoom=0.6
  storage.br.character=p.character
  storage.br.character_unit=p.character.unit_number
end

return world
