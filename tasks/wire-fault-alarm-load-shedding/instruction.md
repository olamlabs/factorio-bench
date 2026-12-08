You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

**Goal:** Commission a ten-panel alarm board on the concrete pad beside the southern shuttle track, and use it to run two machines in the yard: a load-shedding power switch and the gear factory's input inserter. Each panel shows its fault from the live plant signals and is completely blank otherwise.

Place each panel's center within `x = -8` through `9` and `y = 7` through `12`, inclusive, one panel per row below. A panel shows its exact text and item icon only while its rule says it is active; when it is not, it shows no text and no icon. You carry twelve display panels, 36 arithmetic and 36 decider combinators, six constant combinators and 28 medium electric poles, and wire is free. Build only with these. Leave the factory, the shuttle and its schedule, and the sensors intact, apart from the circuit settings of the two machines below.

The sensors, all readable on the circuit network:

- **A**, the factory accumulator's charge in percent (0 to 100), as `signal-A` on the isolated pole at about `x = -7.5, y = -1.5`.
- **T**, the id of the train stopped at the `North works` stop (`signal-T`, none when no train is stopped there), on the isolated pole at about `x = 3.5, y = -1.5`. It is an id, not a fault level; only whether it is above zero matters.
- **R**, the acknowledge input, as `signal-R` on the isolated pole at about `x = -3.5, y = -1.5`. The yard sends it as pulses of `R = 1` about 20 game ticks wide at times of its own choosing; the rest of the time `signal-R` is absent.
- **M**, the firearm magazines in the turret reserve chest at about `x = -5.5, y = 4.5`, and **G**, the iron gear wheels in the gear output chest at about `x = 7.5, y = 4.5`. Wire each chest to read its contents.

Every rule below counts consecutive game ticks, so a run of ticks restarts from zero the first tick its condition is false.

| Panel | Exact text | Item icon | Active when |
| --- | --- | --- | --- |
| 1 | POWER LOW | Accumulator | It turns on when `A < 20`. Once on, it turns off only after `A >= 45` has held for 120 consecutive ticks. |
| 2 | POWER DROP | Substation | It turns on when `A <= 30` and at most 400 ticks have passed since `A` was last `>= 60` (every tick since then has had `A < 60`). Once on, it turns off only after `A >= 60` has held for 180 consecutive ticks. |
| 3 | TRAIN STALLED | Locomotive | More than 1800 consecutive ticks with `T` absent (no train stopped at `North works`), or more than 300 consecutive ticks with `T` above zero (a train kept stopped there). It is off whenever neither holds. |
| 4 | AMMO LOW | Gun turret | `M` has been from 1 to 19 inclusive for at least 60 consecutive ticks. It is off the moment `M` leaves that range, so at `M = 0` it is never active. |
| 5 | AMMO EMPTY | Firearm magazine | `M = 0`. |
| 6 | OUTPUT FULL | Iron gear wheel | It turns on when `G >= 4800` has held for at least 300 consecutive ticks, so a shorter spike must never show. Once on, it turns off only after `G <= 4400` has held for 120 consecutive ticks. |
| 7 | MULTI FAULT | Programmable speaker | Panels 1 to 6 count as faults while they are active by their own rules above. It turns on when two or more are active at once. Once on, it stays on while any of them is active, and turns off only after all six have been inactive for 300 consecutive ticks; a fault inside that stretch restarts the 300. |
| 8 | ESCALATION | Radar | It is on at any tick when three or more of panels 1 to 6 are active, or when MULTI FAULT has been on for at least 600 consecutive ticks and at least one of panels 1 to 6 is active. Once on, it stays on until a tick where `R` is above zero and none of panels 1 to 6 is active, and it is off from that tick. A pulse of `R` while any of panels 1 to 6 is active changes nothing. |
| 9 | FAULT STORM | Hazard concrete | A tick on which at least one of panels 1 to 6 goes from inactive to active is one fault event, however many panels go on at that tick; a panel that goes off at the same tick does not cancel it. It is on at any tick when at least three fault events have happened within the last 1200 ticks, counting this tick and the 1200 ticks before it. |
| 10 | SHED ACTIVE | Power switch | Panel 1, panel 2 or panel 8 is active. |

Panels 7 to 10 do not count themselves or each other as faults.

**Machines.** Two yard machines are yours to wire and configure through their own circuit settings; wire either to your control network the way you wire anything else.

- **Load-shedding switch.** The power switch at about `x = -14, y = 11`, with its own small solar field and a radar behind it, is open or closed by its circuit condition. It must be open at every tick where SHED ACTIVE is active and closed at every tick where it is not.
- **Gear factory inserter.** The inserter at about `x = 15.5, y = 5.5` feeds iron plates to the gear assembling machine at about `x = 13.5, y = 5.5`. It must be stopped by its circuit control (shown as disabled) at every tick where OUTPUT FULL or ESCALATION is active, and must not be disabled by its circuit control otherwise. Once it has been required to be stopped for 400 consecutive ticks, the assembling machine must not finish another gear wheel.

The board is judged on every game tick, on the ten panels, the shed switch and the factory inserter, except that each may lag its rule by up to 5 ticks: a tick is skipped for one of them when its rule changes at that tick, in the 5 ticks before it, or in the 1 tick after it. A panel that shows the wrong text or icon, or shows anything while its rule is inactive, a switch that is in the wrong position, or an inserter in the wrong state, is a mismatch. Zero mismatches at any judged tick is required.

Keep the accumulator bank's power grid and the control grid that supplies your combinators separate; do not tie the poles of the two together. Apart from the two machines above, do not wire anything to the yard's own loaders, inserters, power switches, train stop or the combinators that control them. The shuttle's `North works` entry also carries a yard-held condition (`signal-info = 0`, driven by a locked yard combinator) that the yard uses to keep the train parked there for a while; a train kept there still counts as stopped at `North works`, so `T` stays above zero. Do not put `signal-info` on the sensor poles' network.

While you build, the yard runs its own diagnostic drill so you can watch the sensors move, including `R` pulses. Once you hand over, the yard returns to its normal state (bank fully charged, 25 magazines in the reserve chest, 100 gears in the output chest, the shuttle running) and the board runs unattended through unseen sequences of faults and recoveries. Several faults can overlap, the charge can cross 20, 30, 45 and 60 repeatedly, the charge can fall slowly or quickly, gear spikes can be short or long, the shuttle can be held up for different lengths of time, including just below and just above the limits, fault events can bunch up or spread out around the 1200-tick limit, and `R` pulses can arrive both while faults are active and after they have cleared.
