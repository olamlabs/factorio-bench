You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

**Goal:** Keep the fortress running through raids. The original wells are nearly spent, and attackers come for the rich wells and the pipeline outside the west wall as well as the east and south walls. The flamethrowers and the oil works compete for crude, and the east end never keeps its supply. Expand the oil works to make solid fuel for the steam station and plastic bars while keeping the walls supplied. The map is charted and the mall has building stock. Raids hit while you're working, and any losses carry straight into the unattended run.

The steel depot runs on a fixed evening-shift schedule: its shift clock, indicator lamp, shift circuit poles, steel furnaces, and their circuit wiring are locked (unminable, indestructible, and inoperable) and cannot be rewired or bypassed.

Leave the factory running and defend it on all sides without you there to resupply or repair it by hand. While the factory runs on its own, meet every minimum:

| Output | Minimum per game minute |
| --- | ---: |
| Red science packs made | 101 |
| Green science packs made | 84 |
| Steel plates made | 32 |
| Solid fuel made | 40.75 |
| Solid fuel blocks burned in steam boilers | 27 |
| Plastic bars made | 82.5 |
| Fresh crude oil extracted | 3,450 |

Keep raiders at least six tiles away from assemblers, refineries, chemical plants, furnaces, labs, mining drills, and pumpjacks throughout unattended operation. Lose no more than four wall or gate pieces and two turrets, and lose no pumpjacks, refineries, chemical plants, boilers, steam engines, furnaces, or assemblers. Destroyed pieces still count if replaced.

Drive off raiders so none linger near the base for 30 seconds at the end. Raiders must encounter your flamethrowers, and whenever a raider is in a flamethrower's firing arc, keep that turret working and fueled at least 95% of the time. You don't need to clear the nests.
