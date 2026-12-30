# Theek: product requirements

Version 1, 30 December 2026. Statement 3 of HackSmart 2.0, "Station Back in Service".

## 1. The problem
A swap station is a shop with a rack of chargers, run by a partner who is paid per swap. When charging stops, drivers arrive to an empty shelf, the partner loses income and the network loses swaps. Today a person has to notice, call, describe the fault in words, try what they are told and say whether it worked. Every one of those steps rests on somebody's word.

What is public about Battery Smart: on average 1,310 stations in April to June 2026 (1,408 in FY26) in over 80 cities, more than 300,000 batteries, 44 million swaps and 314.7 crore rupees of revenue in FY26. The prospectus names power cuts, voltage swings, equipment failure and partner-level inefficiency as risks to station uptime (risk factor 21), and the chief executive names station uptime as the third operating challenge. 49 partner relationship managers look after all stations. **No figure for downtime, fault types or repair time is public.** If swaps are lost in proportion to station time, one percent of station time is worth about 3.1 crore rupees of revenue a year; that proportion is our assumption.

## 2. The idea
A partner has no meter, but has dozens of batteries, and every battery reports its own current. So:
- **The batteries report the fault.** Batteries that should be charging and are not open the case. Nobody has to call.
- **The station answers, not the person.** The agent asks for one safe action at a time (press the plug in, move this battery there, reset the breaker once) and reads the result from the battery's current.
- **Nobody can close a case by saying so.** It closes when current has flowed, at every affected socket, in a battery with room to charge. Then it is watched, and it reopens by itself.
- **A station with three dead sockets is a smaller station, not a dead one.** Drivers on the way are kept, held a pair, or sent elsewhere before they arrive.

## 3. People
| Who | Wants | Sees |
|---|---|---|
| Partner (Hindi first, busy, no tools) | The rack working again, no blame, no waiting on a phone line | One instruction at a time, spoken and written, large buttons |
| Driver | Not to arrive for nothing | One message: come, a pair is held, or go there instead |
| Technician | The right part and the reason | A brief: likely cause, proof so far, what was tried, part to bring |
| Control room (operations) | Few cases that need a person, and a reason for each | All cases, the agent's trace, the power to take over |
| Judge | To break it | The real station in their hands, and what the agent knows beside it |

## 4. What a solution must do, and how we show it
| Statement's words | Requirement | Shown live by |
|---|---|---|
| Work out what is likely wrong | R1. Open a case from battery current alone: three readings after charging stops, ten minutes for a socket that stays idle. R2. Keep a probability for every cause, including two causes at once and "something I do not know". R3. Compare with stations on the same power feeder. | A judge hides a fault; the case opens before anybody reports |
| Guide the partner through safe checks | R4. One step at a time, chosen by expected cost, from a fixed catalogue. R5. Read results from current; treat words as weak evidence. R6. A danger word stops everything. | A judge plays the partner, answers by tap or voice, and may lie |
| Bring in a technician when needed | R7. Dispatch when tools are needed, when safe steps run out, or when nothing fits; the brief names the likely part and the proof. R8. Cancel if the station recovers first. | The dead-charger and the "unknown fault" cases |
| Limit the impact on drivers | R9. Re-rate the station by working sockets. R10. For every inbound driver decide keep, hold or redirect, and tell the driver before arrival. | A second judge tries to strand a driver on the city map |
| Confirm the station works before closing | R11. The closing rule in section 2. R12. Watch for 48 hours; reopen without being asked. | "Theek hai" without current: the case stays open |

More: R13. Every step, option and reason is recorded and cannot be edited. R14. The fault mix and each partner's reliability are learned from proven cases. R15. A real laptop or phone on a real charger can be a socket and goes through the same code. R16. Everything runs offline on one laptop with one command.

## 5. Not in scope
Opening chargers, electrical work, payments, penalties, faces, real customer data, moving batteries between stations, a live link to any Battery Smart system.

## 6. How we know it works
Measured on a hidden world that the product cannot read, written by a different author than the diagnosis, with faults the diagnosis was never told about. The rule for the comparison is committed before the run (`docs/EVALUATION.md`).
- **Primary:** share of cases with the right cause, same inference and same order of steps, the partner's word against measured current, over partner error from 0 to 30 percent.
- **Beside it, always:** minutes, false closures, technician visits, socket-minutes lost, unsafe instructions (must be zero), confident wrong answers on unknown faults, drivers stranded and visits wasted.
- **Three fault mixes**, one with 70 percent power problems.
- **Size:** 300,000 batteries reporting once a minute, on one laptop.

## 7. Limits we state ourselves
Our simulated station is small: 12 sockets and about 22 batteries, so that it fits on a screen. The public numbers point to larger ones: 300,000 batteries, less two for each of 100,271 monthly active drivers, leave about 76 per station, and 10.2 million swaps in a quarter are about 86 a day per station. Both are our arithmetic, not company figures. The diagnosis is therefore also timed on a station of 40 sockets.
The station, the drivers and the fault mix are invented. A browser tells whether mains power is present, not how many amperes; such a proof is labelled "power measured". A battery whose radio is silent is unknown, not broken. If a fault leaves charging current normal, we do not see it. Whether batteries report often enough for a two-minute answer is an assumption about the company's telemetry.

## 8. First step of a pilot
Read-only, four weeks, one city: replay battery telemetry beside the station tickets that already exist. Count how many tickets the batteries would have opened first, and how many tickets were closed while a socket was still dead. No change for any partner.
