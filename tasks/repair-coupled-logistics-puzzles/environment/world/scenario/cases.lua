local function parse(text)
  local inputs,outputs={false,false,false,false},{false,false,false,false}
  local from,to=text:match("^(%d+)>(%d+)$")
  for digit in from:gmatch("%d") do inputs[tonumber(digit)]=true end
  for digit in to:gmatch("%d") do outputs[tonumber(digit)]=true end
  return {inputs=inputs,outputs=outputs,label=text}
end
local cases={}
for _,text in ipairs{"1234>1234","1>1234","1234>1","12>13","13>24","123>1234","12>14","1234>24"} do
  cases[#cases+1]=parse(text)
end
return cases
