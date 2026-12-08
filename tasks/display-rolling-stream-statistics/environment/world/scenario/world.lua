local PAD={left=-10,top=-8,right=10,bottom=12}
local KIT={['arithmetic-combinator']=64,['decider-combinator']=64,['selector-combinator']=16,['constant-combinator']=24,['medium-electric-pole']=32}
local red=defines.wire_connector_id.circuit_red
local green=defines.wire_connector_id.circuit_green

local function sig(name) return {type='virtual',name='signal-'..name,quality='normal'} end

local function build_floor(s)
  s.request_to_generate_chunks({0,0},3)
  s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities()) do
    if e.type~='character' then e.destroy() end
  end
  s.destroy_decoratives{area={{-48,-32},{48,32}}}
  local tiles={}
  for x=-48,47 do
    for y=-32,31 do
      local inside=x>=PAD.left and x<PAD.right and y>=PAD.top and y<PAD.bottom
      tiles[#tiles+1]={name=inside and 'refined-concrete' or 'lab-dark-1',position={x,y}}
    end
  end
  s.set_tiles(tiles)
  s.always_day=true
  s.peaceful_mode=true
  game.map_settings.enemy_expansion.enabled=false
  local settings=s.map_gen_settings
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  s.map_gen_settings=settings
end

local GLYPHS={'0','1','2','3','4','5','6','7','8','9','.','-'}

local function panel_messages(i)
  local messages={}
  for code,text in ipairs(GLYPHS) do
    messages[code]={
      condition={first_signal=sig(tostring(i)),comparator='=',constant=code},
      icon=sig(text=='-' and 'minus' or text=='.' and 'dot' or text),
      text=text
    }
  end
  return messages
end

local function build_scaffold(s)
  storage.scaffold={}
  storage.panel_messages={}
  local function fixed(name,x,y)
    local e=assert(s.create_entity{name=name,position={x,y},force='player'})
    e.destructible=false
    e.minable=false
    e.rotatable=false
    e.operable=name=='display-panel'
    storage.scaffold[#storage.scaffold+1]={entity=e,name=name,x=x,y=y,direction=e.direction}
    return e
  end
  local function wire(a,ac,b,bc) assert(a.get_wire_connector(ac,true).connect_to(b.get_wire_connector(bc,true))) end
  local power=fixed('electric-energy-interface',-7,-5)
  power.power_production=1000000000
  power.electric_buffer_size=1000000000
  power.energy=1000000000
  fixed('substation',-6,0)
  local input=fixed('constant-combinator',-4.5,3.5)
  storage.input=input
  local port=fixed('medium-electric-pole',-2.5,.5)
  wire(input,red,port,red)
  local previous=port
  for i=0,8 do
    local panel=fixed('display-panel',-5.5+i,-2.5)
    local behavior=panel.get_or_create_control_behavior()
    behavior.messages=panel_messages(i)
    storage.panel_messages[i+1]=helpers.table_to_json(behavior.messages)
    panel.display_panel_always_show=false
    wire(previous,red,panel,red)
    wire(previous,green,panel,green)
    previous=panel
  end
end

local function equip(p)
  if p.controller_type==defines.controllers.cutscene then p.exit_cutscene() end
  if not p.character then p.create_character() end
  p.set_controller{type=defines.controllers.character,character=p.character}
  p.admin=false
  p.clear_cursor()
  p.clear_items_inside()
  p.teleport({0,0})
  p.zoom=1
  for name,count in pairs(KIT) do p.insert{name=name,count=count} end
  p.set_quick_bar_slot(1,'arithmetic-combinator')
  p.set_quick_bar_slot(2,'constant-combinator')
  p.set_quick_bar_slot(3,'decider-combinator')
  p.set_quick_bar_slot(4,'medium-electric-pole')
  p.set_quick_bar_slot(5,'selector-combinator')
end

local function build(s)
  game.forces.player.research_all_technologies()
  build_floor(s)
  storage.pad=PAD
  build_scaffold(s)
end

return {build=build,equip=equip}
