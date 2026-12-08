You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

**Goal:** Commission the mixed-feed fabrication plant. Complete the missing section of the red sushi belt and control both stages of production and the finite steam backup. The left assembler makes gears and returns them to the same mixed belt that supplies the right assembler. The right assembler must automatically **Set recipe** for each head order. Deliver exactly the requested number of products in order. Do not make future orders early or produce extra products. The dispatch chest is collected automatically as soon as it contains the full current order. Handcrafting is disabled.

The depot introduces finite quantities of iron plates, electronic circuits, copper cable, plastic bars and steel plates at the marked mixed-feed belt. Gear wheels must be made on site from that same iron and recirculated. The depot supplies the total raw quantity needed per order, but can also deliver surplus materials of any of these types at irregular intervals, in packets of up to eight and no more than 30 surplus items per shift. No construction material can be used as an ingredient. Mixed items physically circulate on the belt until taken by an inserter.

| Order product | Quantity |
| --- | --- |
| Yellow transport belt | Even, 2–14 |
| Inserter | 1–7 |
| Burner inserter | 1–5 |
| Advanced circuit | 1–5 |
| Steel chest | 1–2 |

The marked constant combinators are read-only circuit ports:

* **HEAD**: signal `I` identifies the current order, and the product signal gives its requested quantity. While HEAD is active, **NEXT** previews the following order. Do not fabricate it early.
* **FINAL INPUT QUOTA**: total required ingredients for the head order, in item signals (including gears).
* **GEAR INPUT QUOTA**: total iron plates to be consumed by the gear assembler for the head order.
* **RESET Z** (two separate identical ports): `Z=1` while no order is active between orders. Both ingredient quota ports and HEAD are blank during reset. The next order can be the same or a different product.
* **RECEIPT**: `I` is the last accepted order, initially zero.

The two input inserters, final assembler and steam fuel inserter may be configured. The gear recipe, output inserters, dispatch chest, belt scaffold, material ports and power equipment are fixed. You may add circuit wires. You have 8 red belts, 2 arithmetic combinators, 2 decider combinators and 6 medium electric poles. The fuel arm is initially disabled by a circuit condition; the accumulators expose their native charge signal `A` (percent). The plant shares the grid with one to three radars drawing 300 kW each when active. The grid has nine solar panels, four 5 MJ accumulators, one boiler and steam engine, 25,000 units of water and 24 coal in the bunker plus the burner arm's initial coal.

Keep the plant intact. No manual ingredient or product transfer, inventory alterations or bypass of the receiver. At the depot's regular inspections and service events, hold no more than 58 items on the sushi belts and 16 items in staging (machine inventories, inserter hands and dispatch chest). Keep the fabricators and active radars powered, with at least 15.3 MJ total accumulator charge. End each wave with at least 6.5 coal-equivalents in the bunker and boiler combined.

Leave the plant running on its own. A fresh shift starts with cleared transport and production buffers and restored water, charge and coal. Orders arrive in waves, sometimes with four different recipes queued back-to-back. Gear-heavy orders can arrive alongside surplus ingredients and a spike in radar load during darkness. The live demonstration shows the same kinds of changes. Each wave has at least 85 simulated seconds from its first order to its dispatch deadline. Buffers and fuel reserves don't reset between waves; keep the plant working through the return to daylight and the final orders.
