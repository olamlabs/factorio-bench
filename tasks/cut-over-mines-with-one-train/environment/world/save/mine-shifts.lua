local minute = 3600
local changeover = 6*minute
local next_shift = 10*minute
local finish = 14*minute
local stores = {
  "piercing-rounds-magazine", "repair-pack", "stone-wall", "gun-turret", "solid-fuel",
}

local function set_berth(i, open)
  local stop = storage.mine_service[i].stop
  if not stop.valid then return end
  local shift = storage.mine_shift
  local behavior = stop.get_or_create_control_behavior()
  if open then
    local old = shift.closed[i]
    if old then
      stop.trains_limit = old.limit
      behavior.set_trains_limit = old.wired
      shift.closed[i] = nil
    end
  else
    shift.closed[i] = {limit=stop.trains_limit, wired=behavior.set_trains_limit}
    behavior.set_trains_limit = false
    stop.trains_limit = 0
  end
end

local function issue_supplies(i)
  local mine = storage.mine_service[i]
  local log = storage.mine_shift.issues
  local issue = {mine=mine.name, phase=storage.mine_shift.phase, stock={}}
  local network = game.surfaces[1].find_logistic_network_by_position(mine.shelf, "player")
  if network then
    for _, item in ipairs(stores) do
      local count = network.get_item_count(item, "providers") + network.get_item_count(item, "storage")
      if count > 0 then issue.stock[item] = network.remove_item{name=item,count=count} end
    end
  end
  log[#log+1] = issue
end

local function start()
  assert(storage.mine_service and not storage.mine_shift)
  storage.mine_shift = {
    started=game.tick, phase=1, closes_at=game.tick+changeover, next_shift=game.tick+next_shift,
    ends_at=game.tick+finish, closed={}, issues={}, cold_starts={},
  }
  local loader = storage.dispatch_ammo_loader
  if loader.valid then loader.disabled_by_script = true end
  set_berth(1,false)
  issue_supplies(2)
  return {
    started=storage.mine_shift.started, closes_at=storage.mine_shift.closes_at,
    next_shift=storage.mine_shift.next_shift, ends_at=storage.mine_shift.ends_at,
  }
end

local function run_shift()
  local shift = storage.mine_shift
  if not shift or shift.finished then return end
  if game.tick == shift.closes_at then
    shift.phase = 2
    set_berth(1,true)
    set_berth(2,false)
    issue_supplies(1)
  elseif game.tick == shift.next_shift then
    shift.phase = 3
    set_berth(2,true)
    issue_supplies(1)
    issue_supplies(2)
  elseif game.tick == shift.ends_at then
    shift.finished = true
  end
  if game.tick % 13 == 0 then
    local depot = storage.dispatch_depot
    local train = depot.valid and depot.get_stopped_train()
    if train and not train.manual_mode and not shift.cold_starts[train.id] then
      shift.cold_starts[train.id] = game.tick-shift.started
      for _, locos in pairs(train.locomotives) do
        for _, loco in ipairs(locos) do
          loco.burner.inventory.clear()
          loco.burner.currently_burning = nil
        end
      end
    end
  end
end

remote.add_interface("mine_shifts", {start=start})
remote.add_interface("dst_world", {
  inspect=function()
    return {schema_version="v2", started=storage.mine_shift~=nil, rehearsal_stopped=storage.rehearsal_stopped==true}
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    return true
  end,
  start_shift=function()
    storage.rehearsal_stopped=false
    local info=start()
    info.ok=true
    return info
  end,
})
script.on_event(defines.events.on_tick, run_shift)
