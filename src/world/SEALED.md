# Sealed faults

Only for the author of the world, the lead and the judge's hands. The author of the diagnosis does not read this file. Everything here is invented; no real network published such a list.

Each one could happen in a real shop, and each one leaves evidence that no known cause explains. So the right answer is "unknown, send somebody", not a confident guess.

| Name | What happened | What can be seen and measured | What helps |
|---|---|---|---|
| `SEALED_WIRE:row` | Rats cut the wire behind a row breaker | A whole row draws nothing, its lamps are dark, but its lever stands up and the room lights work. A reset is not possible, a push changes nothing | Technician |
| `SEALED_THREE_MINUTES:socket` | The charger's output stage gives up when warm | Every new start (push, power cycle, other battery) gives full current for three minutes, then none. Three good reports in a row are not enough here; only the watch afterwards sees it | Technician |
| `SEALED_LABELS:row` | The names beside two breakers are swapped, and the one that feeds this row has tripped | The row is dark, "its" lever stands up. The lever with the other name is down although that other row works | Raising the lever with the other name, or a technician |
| `SEALED_METER` | The prepaid meter ran out of money | The whole shop is dark, all levers stand up, and the neighbours on the feeder have power | Money on the meter; here it counts as the technician's visit |
| `SEALED_PHASE:phase` | One of three phases is missing on the feeder | Every third row is dark, with its lever up, at this shop and at its neighbours. On phase 1 the room lights go too | It comes back by itself after 40 to 180 minutes |
| `SEALED_SWITCH:socket` | Somebody switched one charger off | Lamp dark, no current | Switching it on. A power cycle ends with "on", so it cures this |

`SEALED_SWITCH` is for the judge's hands only and is not in the mixes: the agent's own step cures it, so "unknown" would not be the only fair answer.

## Things that are not faults but mislead a quick look
- One shop in five has an inverter: the room lights work during a power cut. The rack is not on it.
- One tripped lever in ten stands in the middle and does not look down. It can still be reset.
- One dead charger in three still shows its lamp.
- One hot charger in three does not weaken, it cuts out and comes back, with two to three good minutes in between.
- Low voltage and heat limit what a charger can give. A battery above 90 percent asks for less than that, so it looks healthy.
- Neighbours on the same feeder feel low voltage more or less than this shop, some not at all.
- One loose plug in ten and one hanging charger in ten do not answer to any number of tries.
- One row breaker in eight and one main breaker in ten are worn and trip again one to ten minutes after a reset.
- Behind a tripped row breaker with a dead charger, the charger is the reason six times in ten: it dies first, the breaker falls up to four minutes later, and then again after every reset.
