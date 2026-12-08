local BOARDS=require("boards")
local TEAM,BOARD="team-1","board"
local guards={}

function guards.build(event)
  local st=storage.br; local e=event.entity
  if not(st and e and e.valid and e.surface.index==st.surface) then return end
  local b=e.bounding_box
  for _,stage in ipairs(BOARDS.stages) do
    if b.left_top.x>=stage.x and b.left_top.y>=stage.y and b.right_bottom.x<=stage.x+stage.width and b.right_bottom.y<=stage.y+stage.height then return end
  end
  local stacks={}
  if event.consumed_items and event.consumed_items.valid then stacks=event.consumed_items.get_contents() end
  e.destroy{raise_destroy=true}
  local p=game.get_player(event.player_index)
  for _,stack in ipairs(stacks) do
    local given=p and p.insert(stack) or 0
    if given<stack.count then st.kit.insert{name=stack.name,count=stack.count-given,quality=stack.quality} end
  end
end

function guards.paste(event)
  local e=event.destination
  if not(e and e.valid and e.force.name==BOARD) then return end
  local saved=storage.br.fixed_settings[e.unit_number]
  if not saved then return end
  if e.type=="inserter" then
    e.set_filter(1,saved.filter); e.inserter_filter_mode=saved.mode; e.inserter_stack_size_override=saved.stack
  elseif e.type=="assembling-machine" then
    e.set_recipe(saved.recipe)
  elseif e.type=="splitter" then
    e.splitter_filter=saved.filter; e.splitter_input_priority=saved.input; e.splitter_output_priority=saved.output
  end
end

return guards
