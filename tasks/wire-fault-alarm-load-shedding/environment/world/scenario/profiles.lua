
local profiles = {}

profiles.drill = {
  power = {{at = 300, to = 59, hold = 100}, {to = 30, hold = 100}, {to = 19, hold = 400}, {to = 60, hold = 300}},
  ammo = {{at = 1500, to = 10, hold = 300}, {to = 0, hold = 400}, {to = 25, hold = 300},
    {at = 7500, to = 10, hold = 350}, {to = 0, hold = 450}, {to = 25}},
  gears = {{at = 3500, to = 4800, hold = 900}, {to = 100}},
  train = {{at = 3000, gap = 2000}, {at = 5600, dwell = 360}},
  ack = {{at = 2200}, {at = 5200}},
  tail = 600
}

profiles.p01 = {
  power = {{to = 50, hold = 150}, {to = 19, hold = 80}, {to = 45, hold = 108}, {to = 30, hold = 80}, {to = 45, hold = 125}, {to = 19, hold = 100},
    {to = 44, hold = 150}, {to = 45, hold = 140}, {to = 100}},
  tail = 300
}

profiles.p02 = {
  power = {{to = 60, hold = 100}, {to = 59, hold = 40}, {to = 31, hold = 40}, {to = 30, hold = 60}, {to = 31, hold = 40}, {to = 60, hold = 170},
    {to = 59, hold = 30}, {to = 60, hold = 190}, {to = 59, hold = 80}, {to = 45, hold = 60}, {to = 30, hold = 100}, {to = 60, hold = 200}, {to = 100}},
  tail = 300
}

profiles.p03 = {
  power = {{to = 50, hold = 150}, {to = 21}, {to = 20, hold = 40}, {to = 19, hold = 40}, {to = 20, hold = 40}, {to = 19, hold = 40}, {to = 20, hold = 40},
    {to = 19, hold = 40}, {to = 30}, {to = 44, hold = 40}, {to = 45, hold = 40}, {to = 44, hold = 40}, {to = 45, hold = 40}, {to = 44, hold = 40},
    {to = 45}, {to = 19, hold = 40}, {to = 45, hold = 40}, {to = 19, hold = 40}, {to = 44, hold = 40}, {to = 45, hold = 200}, {to = 100}},
  tail = 300
}

profiles.p04 = {
  gears = {{to = 4799, hold = 300}, {to = 4800, hold = 270}, {to = 4799, hold = 200}, {to = 4800, hold = 320}, {to = 4799, hold = 100},
    {to = 4800, hold = 280}, {to = 4799, hold = 100}, {to = 4800, hold = 400}, {to = 4799}},
  tail = 400
}

profiles.p05 = {
  train = {{gap = 1796}, {gap = 1830}, {gap = 1792}, {gap = 1825}}
}

profiles.p06 = {
  train = {{dwell = 290}, {dwell = 340}, {dwell = 285}, {dwell = 330}}
}

profiles.p07 = {
  ammo = {{to = 21, hold = 80}, {to = 20, hold = 100}, {to = 19, hold = 30}, {to = 20, hold = 100}, {to = 19, hold = 40}, {to = 20, hold = 100}, {to = 19, hold = 50},
    {to = 20, hold = 100}, {to = 19, hold = 100}, {to = 10, hold = 100}, {to = 1, hold = 100}, {to = 0, hold = 100}, {to = 1, hold = 100}, {to = 0, hold = 100}, {to = 19, hold = 100}, {to = 20, hold = 100},
    {to = 40, hold = 100}, {to = 25}}
}

profiles.p08 = {
  gears = {{to = 4800, hold = 320}, {to = 4401, hold = 300}, {to = 4400, hold = 93}, {to = 4401, hold = 100}, {to = 4400, hold = 125}, {to = 4800, hold = 320},
    {to = 4401, hold = 100}, {to = 4400, hold = 140}},
  tail = 400
}

profiles.p09 = {
  power = {{to = 50, hold = 150}, {to = 19, hold = 100}, {to = 45, hold = 150}, {to = 100}},
  ammo = {{to = 20, hold = 1036}, {to = 19, hold = 150}, {to = 20, hold = 294}, {to = 19, hold = 150}, {to = 25}},
  tail = 800
}

profiles.p10 = {
  power = {{at = 300, to = 59, hold = 20}, {to = 30, hold = 40}, {to = 19, hold = 300}, {to = 45, hold = 200}, {to = 100}},
  ammo = {{at = 300, to = 0, hold = 800}, {to = 25}},
  ack = {{at = 1500}, {at = 2800}},
  tail = 700
}

profiles.p11 = {
  power = {{to = 50, hold = 150}, {to = 19, hold = 900}, {to = 45, hold = 150}, {to = 100}},
  ammo = {{to = 20, hold = 600}, {to = 19, hold = 800}, {to = 20, hold = 100}, {to = 25}},
  ack = {{at = 2000}, {at = 2350}},
  tail = 500
}

profiles.p12 = {
  power = {{to = 50, hold = 150}, {to = 19, hold = 400}, {to = 45, hold = 150}, {to = 100}},
  ammo = {{to = 20, hold = 700}, {to = 19, hold = 600}, {to = 20, hold = 100}, {to = 25}},
  train = {{at = 1000, dwell = 340}},
  ack = {{at = 1500}, {at = 3500}, {at = 3700}},
  tail = 600
}

profiles.p13 = {
  gears = {{to = 4799, hold = 300}, {to = 4800, hold = 1200}, {to = 4799}},
  train = {{at = 4000, gap = 2100}},
  power = {{at = 5600, to = 59, hold = 20}, {to = 30, hold = 100}, {to = 19, hold = 1500}, {to = 60, hold = 300}, {to = 100}},
  ammo = {{at = 6000, to = 0, hold = 1800}, {to = 25, hold = 300}},
  ack = {{at = 6500}, {at = 9500}},
  tail = 600
}

profiles.p14 = {
  power = {{to = 50, hold = 150}, {to = 19, hold = 100}, {to = 45, hold = 60}, {to = 19, hold = 100}, {to = 45, hold = 60}, {to = 19, hold = 100}, {to = 45, hold = 200}, {to = 100}},
  ammo = {{to = 20, hold = 1000}, {to = 19, hold = 100}, {to = 20, hold = 80}, {to = 19, hold = 100}, {to = 20, hold = 80}, {to = 19, hold = 100}, {to = 25}},
  train = {{at = 2000, dwell = 320}},
  ack = {{at = 3200}},
  tail = 600
}

profiles.p15 = {
  ammo = {{to = 10, hold = 350}, {to = 0, hold = 450}, {to = 25}},
  tail = 1500
}

profiles.p16 = {
  ammo = {{to = 10, hold = 300}, {to = 0, hold = 400}, {to = 25}},
  gears = {{at = 4000, to = 4800, hold = 400}, {to = 100}},
  train = {{at = 5000, dwell = 320}},
  tail = 1500
}

return profiles
