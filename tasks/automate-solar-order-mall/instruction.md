You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

**Goal:** Build an automatic **Set recipe** controller for this two-stage mall. Gears and electronic circuits feed a flexible assembler making inserters, yellow transport belts and assembling machine 1s. Manufacture and dispatch every order in ascending order ID, without starting future orders early, making wrong products or overproducing. This includes consecutive orders for the same product.

The powered scaffold supplies iron plates and copper cable, transports intermediates, separates finished products into `DISPATCH`, and removes rejected ingredients. Its three assemblers, supply, transport, power and signal publishers are fixed. Do not change their inventories, filters or transport settings, add production machines or modules, or hand-feed products or ingredients. You may change assembler recipes/circuit settings and add or change control wiring; no particular controller layout or wiring is required. Imported blueprints, crafting, editor and admin controls are unavailable; copying your own construction is allowed.

The finite kit contains 30 decider combinators, 16 arithmetic combinators, 8 constant combinators, 20 small electric poles and 12 lamps. The normal engineer has a +30 build/reach bonus.

### Interfaces

| Port | Position | Meaning |
| --- | --- | --- |
| SLOT 1–3 | x = -14.5, -10.5, -6.5; y = 0.5 | Each separate port emits `I` (order ID) and one product signal (item quantity). Empty slots emit nothing. Slots are reused; position is not priority. |
| RECEIPT | (-18.5, 6.5) | `I` is the last accepted order ID, zero after reset. Order IDs increase strictly within each stream, with gaps; only the lowest active order ID is accepted, once its entire quantity is physically in `DISPATCH`. The receiver removes those units, sets the receipt to that ID and frees the slot. |
| RESET | (-18.5, 0.5) | `Z=1` while physical buffers and in-flight crafts clear, production/transport pause and order slots are blank. It can be asserted again at any time, including in the middle of a craft or right after it ends. Your controller remains intact and running; discard its order-local memory. New orders start only after `Z` returns to zero. |
| Stock/input poles | x = -7.5, 0.5, 8.5; y = 6.5 | Red: gear/circuit bank contents, not items in machines or transport. Green: iron-plate and copper-cable source availability, each 200 when supplied and zero when unavailable. These signals do not count ingredients already inside machines. |
| Machine ports | (-5.5, 1.5), (8.5, -0.5), (4.5, 4.5) | Separate green connections to the gear, circuit and final assemblers respectively. There is no shared recipe bus. |
| DISPATCH read pole | (-3.5, 4.5), red | Actual finished-product contents of the dispatch chest. |

| Ordered product | Item quantity |
| --- | --- |
| Inserter | 1–10 |
| Yellow transport belt | 2–20, always even because its recipe produces two belts |
| Assembling machine 1 | 1–20 |

### Limits

Keep no more than **10 unconsumed gears** and **17 unconsumed electronic circuits** across the whole plant, including chests, every machine inventory, rejected ingredients, inserter hands, spilled items and player holdings. Ingredients already consumed by an in-progress craft are not reserves. These caps apply during production, recipe changes, outages and recovery, not just when the plant is idle.

The mall runs on a sealed solar-accumulator microgrid to the north-east of the scaffold in permanent daylight. Any low-power or no-power state on a powered machine or inserter, or a drained accumulator, is a brownout, and no brownout is allowed, including during recovery from an outage. The accumulator keeps its charge from one order stream to the next.

Iron and cable supplies can fail independently or together, then recover. A failure stops that raw material at the supply chests only: material already inside machines, inserter hands and transport stays there, keeps moving and can still be used. Already crafted intermediates and finished products are never removed. Skip unavailable intermediate work without blocking healthy work. When a belt order is at the head of the line during a cable outage, fulfil it before cable returns rather than waiting for cable; it needs none. If the head cannot finish, later IDs must wait; a later belt order must not bypass an earlier blocked inserter or assembler order. Real intermediate reserves may still be used. Resume automatically when supply returns.

The scripted demo runs the same lifecycle on a loop, starting each cycle with RESET, so outages, resets, order slots and the power draw can all be watched live. The mall must keep serving new order streams, each started by the same reset protocol, and they can differ from the demo in order mix, slot reuse, outage timing, resets in the middle of crafts and demand bursts. Serve them using newly crafted products. Leave the mall running on its own; it needs to hold up without you babysitting it.
