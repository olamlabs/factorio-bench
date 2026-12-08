You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

**Goal:** Get Lower Lease supplying chemical science again. Leave the works running on its own through three consecutive day–night cycles. The yard battery carries its charge over between cycles; it isn't topped up at shift changes.

The first cycle is clear. At the start of the second cycle, a tanker empties **Lubricant dispatch** and clouds reduce the solar array to 75% of normal output. At the start of the third, a tanker empties **Light oil dispatch** and the array drops to 65% of normal. Both percentages scale the normal day–night output. The array makes no power at night.

The map marks the oil lines, cracking valves, and dispatch tanks. The water line and science overflow belts are in place, and both Lower Lease wells already have pumpjacks; the other wells and old coal seams are spent.

You don't need to wait for the tankers yourself. Each cycle must meet its own minimums; production from one cycle doesn't make up a shortfall in another.

| Minimum output | Day 1 | Day 2 | Day 3 |
| --- | ---: | ---: | ---: |
| Plastic bars | 110 | 90 | 96 |
| Advanced circuits | 66 | 58 | 63 |
| Sulfur | 55 | 22 | 22 |
| Chemical science packs | 44 | 38 | 42 |
| Automation science packs | 47 | 40 | 42 |
| Logistic science packs | 44 | 40 | 42 |
| Petroleum gas | 2,110 | 1,600 | 1,900 |
| Light oil produced | 1,880 | — | — |
| Fresh lubricant | — | 650 | — |
| Light oil in dispatch at end of day | — | — | 1,000 |

Light oil sent to cracking or burned as solid fuel doesn't count toward the Day 3 dispatch order.

Play as the engineer already in the game; connecting a second game client or player to this map voids the result.
