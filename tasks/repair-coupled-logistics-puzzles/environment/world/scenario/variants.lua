local function rotated(list,shift)
  local out={}
  for i=1,#list do out[i]=list[(i+shift-1)%#list+1] end
  return out
end
local ordered={"iron-plate","copper-plate","steel-plate","coal","stone","plastic-bar"}
local reversed={"plastic-bar","stone","coal","steel-plate","copper-plate","iron-plate"}
return {
  {label="cycle",cycles={rotated(ordered,0),rotated(ordered,3)}},
  {label="stagger",cycles={rotated(ordered,2),rotated(reversed,1)}},
}
