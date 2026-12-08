local variants=require("variants")
local first=require("interchange").stages[1]
first.name="Interchange"; first.x=0; first.y=0; first.sec=150
first.inputs={}; first.outputs={}
for _,p in ipairs(first.pairs) do
  first.inputs[#first.inputs+1]={at=p.from,item=p.item}
  first.outputs[#first.outputs+1]={at=p.to,item=p.item}
end
first.pairs=nil
first.live={{}}
local second=require("sushi")
second.name="Sushi switchback"; second.stage=2; second.x=64; second.y=0; second.sec=150
second.inputs={{at=second.sources[1].at,mix=true}}
for _,p in ipairs(second.outputs) do p.at=p.to; p.to=nil; p.rate=nil end
second.sources=nil; second.origin=nil
second.live=variants
local third={stage=3,name="Lane repair",x=0,y=64,width=42,height=36,sec=210,
  inputs={{at={"north",2},item="copper-plate"},{at={"north",3},item="iron-plate"}},
  outputs={{at={"east",34},item="electronic-circuit"}},lane_cell=true,live={{}}}
local fourth={stage=4,name="Cut-set balancer",x=64,y=64,width=32,height=16,sec=90,
  inputs={},outputs={},walls=require("balancer-walls"),live=require("cases")}
for _,y in ipairs({1,6,10,14}) do fourth.inputs[#fourth.inputs+1]={at={"west",y},item="iron-plate"} end
for _,y in ipairs({2,7,9,14}) do fourth.outputs[#fourth.outputs+1]={at={"east",y},item="iron-plate"} end
return {stages={first,second,third,fourth},
  products={"iron-plate","copper-plate","steel-plate","coal","stone","stone-brick","sulfur","plastic-bar","copper-cable","electronic-circuit"},
  kit={["transport-belt"]=425,["underground-belt"]=96,splitter=12}}
