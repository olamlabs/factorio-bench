local locals = {}
local d = defines.direction

function locals.starter_copper(cell)
  local chest = cell.copper_input
  local top_up = 420-chest.get_item_count()-cell.iron_input.get_item_count()
  if top_up > 0 then chest.insert{name='copper-ore',count=top_up} end
end

function locals.iron(ctx, cell)
  local put = ctx.put
  local seam, drills = {}, {}
  for _, x in ipairs{10.5,14.5,18.5,22.5} do
    for dx = -1,1 do
      for dy = -1,1 do
        local e = put('iron-ore',x+dx,-24.5+dy,nil,{amount=5,force='neutral'})
        seam[#seam+1] = {entity=e,position=e.position,amount=e.amount}
      end
    end
    drills[#drills+1] = put('electric-mining-drill',x,-24.5,d.south)
  end
  for x = 10.5,26.5 do
    put('fast-transport-belt',x,-22.5,x == 26.5 and d.south or d.east)
  end
  put('fast-transport-belt',26.5,-21.5,d.south)
  put('fast-transport-belt',26.5,-20.5,d.south)
  put('bulk-inserter',27.5,-20.5,d.west)
  put('substation',15,-17)
  put('substation',25,-16)
  ctx.label(16,-28,'LOCAL IRON — FINITE')
  locals.starter_copper(cell)
  return seam, drills
end

function locals.refresh(surface,seam,drills,name)
  for _, point in ipairs(seam) do
    if point.entity.valid then
      point.entity.amount = point.amount
    else
      point.entity = assert(surface.create_entity{name=name,position=point.position,amount=point.amount})
      point.entity.minable = false
    end
  end
  for _, drill in ipairs(drills) do drill.update_connections() end
end

return locals
