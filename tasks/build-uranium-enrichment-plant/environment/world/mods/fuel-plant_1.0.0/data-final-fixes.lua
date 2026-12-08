local function recipe(name,time,ingredients,results,category)
  local r=data.raw.recipe[name]
  r.energy_required=time
  r.ingredients={}
  for _,i in ipairs(ingredients) do r.ingredients[#r.ingredients+1]={type="item",name=i[1],amount=i[2]} end
  r.results={}
  for _,i in ipairs(results) do r.results[#r.results+1]={type="item",name=i[1],amount=i[2]} end
  r.category=category
  r.allow_productivity=false
end
recipe("kovarex-enrichment-process",10,{{"uranium-235",40},{"uranium-238",12}},{{"uranium-235",43},{"uranium-238",8}},"centrifuging")
recipe("uranium-fuel-cell",12,{{"uranium-235",3},{"uranium-238",12},{"iron-plate",4}},{{"uranium-fuel-cell",6}},"crafting")
recipe("rocket-fuel",8,{{"solid-fuel",10},{"iron-plate",4}},{{"rocket-fuel",2}},"crafting")
recipe("nuclear-fuel",12,{{"uranium-235",2},{"uranium-238",4},{"rocket-fuel",2}},{{"nuclear-fuel",1}},"crafting")

local supply=data.raw["electric-energy-interface"]["electric-energy-interface"]
supply.energy_production="4MW"
supply.energy_source={
  type="electric",
  usage_priority="primary-output",
  buffer_capacity="85MJ",
  output_flow_limit="7MW",
}
supply.gui_mode="none"
supply.allow_copy_paste=false
