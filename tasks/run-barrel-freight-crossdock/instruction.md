You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

**Goal:** Keep the Cross-dock shuttle supplying Quarry, Relay, and Breakwater, and the Arsenal freight supplying Magazine Exchange, through a crew shift you will not see in advance. Their tracks cross at grade; keep both routes running without collisions. Leave both services running on their own; nobody is taking over the controls after you leave.

The crews draw supplies from chests on the striped dispatch platforms and liquid from the tank on each striped bay, one normal batch every two game minutes while their stop is open:

| Dispatch platform | Piercing rounds magazines | Repair packs | Walls | Gun turrets | Solid fuel | Liquid |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Quarry | 54 | 24 | 40 | 9 | 24 | 900 water |
| Relay | 43 | 38 | 24 | 7 | 38 | 1,200 lubricant |
| Breakwater | 76 | 25 | 31 | 8 | 27 | 1,500 light oil |
| Magazine Exchange | 180 | — | — | — | — | — |

Any platform can surge for part of the shift. During a surge its crews draw extra magazines (Quarry +27, Relay +22, Breakwater +38, Magazine Exchange +180 per draw); the other goods stay at the normal batch.

Each platform has to be supplied at least this share of what its crews draw while its stop is open, over the whole shift:

| Dispatch platform | Goods | Liquid |
| --- | ---: | ---: |
| Quarry | 93% | 93% |
| Relay | 93% | 93% |
| Breakwater | 85% | 93% |
| Magazine Exchange | 93% | — |

The bays have no room for a stockpile. At no point may a bay island hold more than four normal batches of any good anywhere on it (chests, belts, inserters, or vehicles — including ammo or parts staged for Breakwater's defenses), and Magazine Exchange may hold no more than six normal batches of magazines. A bay's tanks plus any filled barrels anywhere on it, at 50 units per barrel, may not hold more than six normal liquid batches.

Quarry, Relay, and Breakwater close their receiving stops and suspend their crews' draws at different times, sometimes two at once, and reopen later. Magazine Exchange never closes. Either loading bank can lose supply for most of a shift: Bank A at its marked disconnect, or Bank B when its requesters are cut off. The yard's fabricators and robots keep Bank B and Arsenal supplied the rest of the time. The solid fuel and liquid reservoirs are already stocked; you don't need to build mines or an oil refinery. The coal seam is almost spent, and the Cross-dock yard's fuel supply can also run short for part or all of a shift. The maintenance stores and reserve fuel are marked on the map.

The bays' liquid goes by barrel. The yard has exactly 240 barrels, all empty, in the chest at Cross-dock barrels. Barrels, storage tanks, fluid wagons, cargo wagons, locomotives, roboports, and landfill can't be crafted, and the bay tanks can't be picked up. The three filling machines beside the Cross-dock barrels stop are already piped to their reservoirs, and each bay already has its emptying machine. The maintenance stores have parts to finish the loading and return connections. Each bay is surrounded by water channels that only the rails cross.

The shift is already running while you play, so you can watch closures, outages, and surges as they happen. The crews run fresh shifts after you leave, and those will not follow the same order. Deliveries are counted from what crews actually take, not from stock sitting in chests.

Watch Breakwater's southern wall. Biter patrols probe Breakwater while you play, and heavier patrols come during the shifts after you leave. The garrison has standard projectile research, but none of the repeatable damage upgrades.
