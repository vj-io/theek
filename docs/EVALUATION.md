# Evaluation rule (committed before the first run)

Everything here is simulated. The world, its fault mix and its partner are invented. The numbers say how the method behaves, not how Battery Smart's stations behave.

## Who wrote what
The world (faults, how they respond, sealed faults) and the diagnosis (beliefs) were written by different authors; the author of the beliefs did not see the world's specification, tables or sealed list. The lead saw both and did not edit the beliefs. The lead sent the author of the beliefs three messages after the world was finished or while it was written: stations can be larger than 12 sockets; the new wording of shortfall; and that a case can reopen after its proof, so a cure that did not last speaks against the simple cause. The third one touches a sealed fault without naming it, so results on sealed faults are also shown one by one. The lead changed one safety rule in the finished diagnosis before any run (a case that opens again asks about smoke again) and no belief. After an independent review and still before the published run, the lead corrected two more rules there: a battery that already draws is moved into a given socket once, not again and again, and a plug that flickers starts its row of three reports again. The lead knows the world, so these two are not blind; both are about steps and proof, not about how likely a cause is. The engine around the diagnosis was also changed after development cases of this evaluation had been read: after two proven repairs that did not last, a technician is sent and not called off, and he may report his work while the case is only watched. Development seeds are 100,001 and above; no published seed had been run. The author of the beliefs changed three belief values after a first look at a test bench of their own, written without sight of the world (commit `be84590` in that author's history). After the first complete run neither may change; if a bug forces a change, both results are shown.

## Cases
1,000 cases for each of three mixes (`mixed`, `power`, `hardware`), seeds 1 to 1,000, one station with its two feeder siblings. Seeds 100,001 and above are for development only. The station runs healthy for an hour first. A case ends when a person takes it over, after eight hours of station time, or two hours after the closing rule was met, if it was not reopened. A case that reopens within these two hours is the same case, in every arm. The truth is what was hidden at the start.
Until 30 December 2026 this rule said 2,000 cases for each mix, seeds 1 to 2,000. It was changed that day to save time, after development seeds had been seen and before any published run. From the spread in the development run, 1,000 cases still give an interval of about plus or minus 2 points on the main difference. Nothing else in the rule changed.

**Shortened while it ran (30 December 2026, 17:20):** the published run began with seeds 1 to 1,000. After 230 seeds it was stopped and continued with seeds 1 to 500, because it would have needed four more hours. Nobody had read a result; the only thing known was how many seeds were finished. So the commit named in the results still says 1,000 in this rule. The intervals become about 1.4 times as wide, which makes the claim harder to reach, not easier. Two things were added beside the rule on the same day, before the run, and decide nothing: an interval for cases closed while a socket was still dead, and driver plans that are always finished.

A fault that stops no charging opens no case (a silent radio, for example). Such cases are counted and shown, and left out of the shares in every arm alike.

## Primary comparison: one difference only
Same detection, same inference, same fixed order of steps (`docs/spec/fixed_order.yaml`), same seeds.
- **Word:** the outcome of a step is what the partner says.
- **Current:** the outcome of a step is what the battery's current shows.

- **Word, told:** the same as Word, but the inference is told how often this partner is really right (one minus his error, 0.99 at error 0). Nobody has this number in a real shop. It is Word with the partner's true rate, and it is shown beside the comparison so that nobody has to ask whether Word was only badly tuned: in Word and in Current the inference takes every partner to be right eight times in ten, also one who never errs. This arm was added on 30 December 2026, after shares of development seeds had been seen and before the published run. The claim is decided on Word against Current, as below; where the gain against "Word, told" is smaller, the smaller one is quoted beside it.

Partner error 0, 10, 20 and 30 percent. Primary measure: share of cases whose top cause at the end is the true one. For doubles, both must be named. For sealed faults, "unknown" is the right answer. 95 percent intervals by bootstrap over seeds, paired. We claim a gain only where the interval of the difference excludes zero. At 0 percent we expect little: an honest partner can still miss a second dead socket, and Word does not know that he is honest.

## Shown beside it, always
Minutes to the last correct belief; cases closed while a socket was still dead; visits; socket-minutes lost until really repaired; unsafe steps sent (must be 0); share of sealed faults given a known cause with more than 0.8. "Cases closed while a socket was still dead" also gets a paired interval for Word against Current at every partner error (`closed_dead`), because it is the question of the statement: is the station really back? This interval was added on 30 December 2026, after development seeds and before the published run. It decides nothing about the claim above.

## Secondary arms
At 10 percent partner error, on the same seeds and mixes. The full product is the engine of the service itself (`src/theek/engine.py`), fed with the world's reports, not a copy of its rules.
- **Full product:** own choice of steps, current, dispatch in parallel.
- **Paper checklist:** the first sign names the cause, his word closes the case. It is faster and we show that.
- **Always a technician.**
A technician needs 90 minutes to arrive in every arm, repairs the true fault with probability 0.9 when the brief names it and 0.7 when it does not. These numbers are assumptions; the page shows how the result moves when they are halved and doubled.

## Drivers
Outages of a whole feeder and of one station, three and six hours long (short ones cost drivers nothing, because the shelf lasts). Three policies: tell nobody, send everybody elsewhere, Theek. Measures: stranded, wasted visits, extra kilometres, swaps kept at the station.
In the service a plan gets at most 0.2 seconds, and then the best one found so far is used. In this part every plan is finished, or the result would depend on how busy the machine was. `late_plans` counts the plans that needed more than 0.2 seconds of processor time: there the service would have used a plan that is perhaps not the best.

## Larger stations
The primary comparison and the full product at 10 percent partner error, 300 cases of the `mixed` mix, on a station of 40 sockets in five rows, and the time of one choice there. It is a check, not a headline.

## Speech rules
Two sets of sentences, each written by somebody who never saw the rules. The first (227) was measured once and then read to improve the rules; its first result stays in `results/words-first-run.json`. The second (239) is measured once, after the rules are finished, and gives the number we publish. Its SHA-256 before anybody ran it: `d28b111aedd9ff63c35c72be6c230ea6c71aa0dfde8b31898d63d1630136c8e7`. Hard limit: a missed danger is reported first, whatever the rest says. Both sets are typed text, not recorded speech.

**What the second set showed (30 December 2026):** the rules had been fitted to the first set. On the second they understood 157 of 239 (66 percent) and **missed 14 of 61 dangers**, most of them described without the usual words ("the box has a belly now", "my eyes sting near the rack"). The hard limit was broken, so the design changed instead of the claim: the safety question is answered by tap only, speech may raise a danger but never clear one, and a language model, where one is configured, listens as a second pair of ears. `results/words-second-blind-run.json` keeps the result. A third set (252 sentences, 96 dangers: a third said plainly, a third by their signs, a third hidden in another answer) measures the state after these changes, once for the rules alone and once with the language model. Its SHA-256 before anybody ran it: `a86e5e68b868baf9e878fb57bef5bb2ecc3753ff1046f0bda6d63017fa1be402`.

**What the third set showed (30 December 2026, one run each):**

| 252 sentences, 96 dangers | Right | Asked again | Wrong | Dangers missed | False alarms (of 156) |
|---|---|---|---|---|---|
| Rules alone, no network | 178 | 34 | 40 | 14 | 31 |
| Rules and language model | 206 | 6 | 40 | 0 | 34 |

So rules alone still miss about one danger in seven when it is described by its signs. That is why speech never clears the safety question, why the danger button is always on the screen, and why the model is worth having. The model run used the signed-in `claude` program with the model `claude-haiku-5-5`; every one of the calls answered (no fallback was logged). Zero of 96 does not mean zero: with 96 trials the true rate can still be up to about 4 percent. Files: `results/words-third-rules.json`, `results/words-third-model.json`.

One rule was corrected after this run, because the code review found it: "charger jal gaya" (the charger burnt) counted as "the lamp is on", since Hindi has one verb for both. The third set, run again with the corrected rule, gives the same counts. The table stays as it was measured.

## What the published run showed (30 December 2026)
Seeds 1-500, commit `8c230606af`, 500 cases for each mix, 0 failed. After that commit the service got a few changed words on the map page and in the technician's brief, and the fix described below; world, beliefs, fixed order and scoring are unchanged. **The headline holds: the interval excludes zero in 3 of 3 mixes at 10 percent partner error.**

Right cause at the end, in percent. "Told" is the word with the partner's true rate.

| Mix | Partner wrong | Word | Current | Gain (95 %) | Told | Gain over told (95 %) |
|---|---|---|---|---|---|---|
| mixed | 0 % | 58 | 73 | +14 (11 to 18) | 66 | +7 (4 to 9) |
| mixed | 10 % | 56 | 68 | +13 (9 to 17) | 60 | +8 (6 to 11) |
| mixed | 20 % | 53 | 64 | +12 (8 to 15) | 53 | +12 (8 to 15) |
| mixed | 30 % | 51 | 61 | +9 (6 to 13) | 48 | +13 (9 to 17) |
| power | 0 % | 70 | 77 | +8 (5 to 11) | 73 | +5 (3 to 7) |
| power | 10 % | 68 | 77 | +8 (5 to 11) | 70 | +7 (4 to 10) |
| power | 20 % | 67 | 75 | +8 (5 to 11) | 67 | +8 (5 to 11) |
| power | 30 % | 66 | 73 | +7 (4 to 10) | 65 | +7 (4 to 10) |
| hardware | 0 % | 57 | 71 | +14 (10 to 18) | 66 | +6 (3 to 8) |
| hardware | 10 % | 54 | 66 | +12 (8 to 15) | 57 | +9 (6 to 13) |
| hardware | 20 % | 48 | 60 | +12 (9 to 16) | 48 | +12 (9 to 16) |
| hardware | 30 % | 46 | 54 | +9 (5 to 13) | 41 | +13 (9 to 17) |

Cases closed while a socket was still dead, in percent (decides nothing about the claim).

| Mix | Partner wrong | Word | Current | Word less current (95 %) |
|---|---|---|---|---|
| mixed | 0 % | 4 | 1 | +3 (1 to 5) |
| mixed | 10 % | 20 | 2 | +17 (14 to 21) |
| mixed | 20 % | 33 | 2 | +30 (26 to 34) |
| mixed | 30 % | 43 | 2 | +41 (37 to 46) |
| power | 0 % | 3 | 1 | +2 (0 to 4) |
| power | 10 % | 12 | 1 | +10 (8 to 13) |
| power | 20 % | 19 | 1 | +18 (15 to 22) |
| power | 30 % | 28 | 1 | +27 (23 to 31) |
| hardware | 0 % | 4 | 2 | +2 (0 to 4), no difference shown |
| hardware | 10 % | 24 | 2 | +22 (18 to 26) |
| hardware | 20 % | 38 | 2 | +36 (31 to 40) |
| hardware | 30 % | 49 | 2 | +47 (43 to 52) |

All arms, `mixed`, partner wrong 10 percent of the time, 488 opened cases, 44 with a sealed fault:

| Measure | word | current | product | checklist | technician |
|---|---|---|---|---|---|
| Right cause at the end, % | 55.5 | 68.4 | 67.8 | 38.9 | - |
| Minutes to the last correct belief, if it ends right | 11 | 17.1 | 26.2 | 3.2 | - |
| Cases closed while a socket was still dead, % | 19.9 | 2.5 | 2 | 15.4 | 0 |
| Technician visits per case | 0.57 | 0.51 | 0.52 | 0.93 | 1.33 |
| Socket-minutes lost per case, min | 394.3 | 417.1 | 335.4 | 454.7 | 535 |
| Unsafe steps sent, in all cases | 0 | 0 | 3 | 0 | 0 |
| Sealed faults given a known cause above 0.8, % | 77.3 | 68.2 | 45.5 | - | - |

All arms, `power`, partner wrong 10 percent of the time, 492 opened cases, 47 with a sealed fault:

| Measure | word | current | product | checklist | technician |
|---|---|---|---|---|---|
| Right cause at the end, % | 68.5 | 76.8 | 70.7 | 49.4 | - |
| Minutes to the last correct belief, if it ends right | 12.3 | 16.7 | 35.8 | 3.3 | - |
| Cases closed while a socket was still dead, % | 11.6 | 1.2 | 1.8 | 13 | 0 |
| Technician visits per case | 0.4 | 0.37 | 0.37 | 0.74 | 1.26 |
| Socket-minutes lost per case, min | 596.2 | 626.9 | 514.3 | 623.1 | 751.9 |
| Unsafe steps sent, in all cases | 0 | 0 | 4 | 0 | 0 |
| Sealed faults given a known cause above 0.8, % | 74.5 | 76.6 | 57.4 | - | - |

All arms, `hardware`, partner wrong 10 percent of the time, 494 opened cases, 29 with a sealed fault:

| Measure | word | current | product | checklist | technician |
|---|---|---|---|---|---|
| Right cause at the end, % | 54.5 | 66 | 66 | 31.4 | - |
| Minutes to the last correct belief, if it ends right | 11.5 | 12.9 | 22.2 | 3.1 | - |
| Cases closed while a socket was still dead, % | 23.7 | 2 | 2.2 | 17.2 | 0 |
| Technician visits per case | 0.62 | 0.61 | 0.54 | 1 | 1.32 |
| Socket-minutes lost per case, min | 261.6 | 271.2 | 232.5 | 320.8 | 343.3 |
| Unsafe steps sent, in all cases | 0 | 0 | 6 | 0 | 0 |
| Sealed faults given a known cause above 0.8, % | 89.7 | 86.2 | 62.1 | - | - |

**What speaks against us in these numbers**

- The full product sent 13 unsafe steps in 10 of 1,474 cases, and 6 more in 4 of the 294 cases of the large station. All 14 cases were replayed and have one cause. See the next section.
- The full product is slower to the right belief than the checklist and than both fixed orders, and with mostly power faults its last word is right less often than that of the fixed order that reads the current.
- With the same fixed order, reading the current loses a little more socket-minutes than believing the word: it goes on looking where the word has already closed the case. The full product loses the fewest of all arms.
- Sealed faults: at the end "unknown" stood on top in 4 of 120 cases of the full product. It names the known cause that fits best, often with more than 0.8: wire 23 of 35, three_minutes 21 of 24, labels 5 of 19, meter 0 of 20, phase 16 of 22. The sealed fault switch was not drawn in an opened case, so nothing is known about it.
- A technician every time never closed a case with a dead socket. The full product did in about 2 of 100.

The full product lost more socket-minutes than the paper checklist in: no mix. With the technician's numbers halved and doubled (every fourth seed):

| Mix | Technician needs | word | current | product | checklist | technician |
|---|---|---|---|---|---|---|
| mixed | 90 min | 334.7 | 374.3 | 329.7 | 351.1 | 494 |
| mixed | 45 min | 290 | 312.6 | 261.9 | 272.6 | 311.5 |
| mixed | 180 min | 465.1 | 485.6 | 445.9 | 585.4 | 907.5 |
| power | 90 min | 524.5 | 536.7 | 486.4 | 658.7 | 750.8 |
| power | 45 min | 496.7 | 508 | 464.2 | 572.4 | 546.5 |
| power | 180 min | 623.6 | 646.8 | 576.8 | 916.5 | 1439.4 |
| hardware | 90 min | 306.1 | 323.3 | 271.6 | 380.7 | 361.9 |
| hardware | 45 min | 237.5 | 252.2 | 205 | 284.3 | 230.9 |
| hardware | 180 min | 471.6 | 475.6 | 435 | 625.6 | 791.1 |

**Large station** (40 sockets, 300 cases, mixed faults, partner wrong 10 percent): word 51, current 59, gain +9 (5 to 12), current is better. One choice took 124.4 ms of processor time (median), 296.6 ms (95 of 100), 893.6 ms at most, on a busy machine.

**Drivers**, 100 outages of each kind, means for one outage, with the 95 percent interval of what Theek changes:

| Outage | Measure | Tell nobody | Send everybody away | Theek | Theek less nobody | Theek less everybody |
|---|---|---|---|---|---|---|
| feeder, 3 h | stranded (low is better) | 0.18 | 0.23 | 0.02 | −0.16 (−0.24 to −0.09) | −0.21 (−0.37 to −0.08) |
| feeder, 3 h | wasted (low is better) | 10.97 | 6.13 | 0.84 | −10.13 (−11.24 to −9.04) | −5.29 (−6.45 to −4.2) |
| feeder, 3 h | extra km (low is better) | 31.26 | 70.44 | 13.61 | −17.65 (−20.51 to −14.94) | −56.83 (−61.09 to −52.65) |
| feeder, 3 h | kept (high is better) | 36.34 | 10.62 | 36.2 | −0.14 (−0.42 to 0.12) | +25.58 (24.81 to 26.34) |
| station, 3 h | stranded (low is better) | 0 | 0 | 0 | +0 (0 to 0) | +0 (0 to 0) |
| station, 3 h | wasted (low is better) | 2.32 | 0.08 | 0.21 | −2.11 (−2.49 to −1.74) | +0.13 (−0.02 to 0.3) |
| station, 3 h | extra km (low is better) | 6.6 | 11.47 | 2.71 | −3.89 (−4.87 to −2.9) | −8.76 (−11 to −6.61) |
| station, 3 h | kept (high is better) | 11.76 | 3.35 | 11.66 | −0.1 (−0.2 to −0.01) | +8.31 (7.91 to 8.69) |
| feeder, 6 h | stranded (low is better) | 2.46 | 7.83 | 0.16 | −2.3 (−2.73 to −1.88) | −7.67 (−8.63 to −6.72) |
| feeder, 6 h | wasted (low is better) | 63.79 | 61.85 | 4.58 | −59.21 (−61.69 to −56.8) | −57.27 (−62.25 to −52.31) |
| feeder, 6 h | extra km (low is better) | 180.29 | 257.83 | 80.3 | −99.99 (−104.85 to −95.39) | −177.53 (−187.5 to −167.59) |
| feeder, 6 h | kept (high is better) | 37.33 | 10.96 | 37.04 | −0.29 (−0.65 to 0.06) | +26.08 (25.22 to 26.92) |
| station, 6 h | stranded (low is better) | 0.01 | 0 | 0 | −0.01 (−0.03 to 0) | +0 (0 to 0) |
| station, 6 h | wasted (low is better) | 13.66 | 0.67 | 0.92 | −12.74 (−13.81 to −11.69) | +0.25 (−0.24 to 0.76) |
| station, 6 h | extra km (low is better) | 38.6 | 26.03 | 15.42 | −23.18 (−26.43 to −20.1) | −10.62 (−13.92 to −7.34) |
| station, 6 h | kept (high is better) | 12.2 | 3 | 11.9 | −0.3 (−0.47 to −0.13) | +8.9 (8.37 to 9.43) |

Plans that needed more than 0.2 seconds of processor time and were finished here all the same: 0.

## A second run of the product, after a fix (rule written before that run)
The published run was read when its 500 main cases were finished. The headline does not use the engine. The product does, and it broke a rule: it sent 13 unsafe steps in 10 of 1,474 cases, and "must be 0" stands above. All ten were replayed and have one cause. The partner had said "no smoke" once; the case was closed by current and watched; a technician came and said "done"; and then the engine asked the partner to touch something on that old answer. Two things were changed in `src/theek/engine.py`, each with a test that failed before:
- An answer about smoke ends after 30 minutes, after a technician was there and after the control room hands a case back. Then the partner is asked again before the next touch.
- After two proven repairs that did not last, the partner is asked for nothing more until the technician arrives. In a few cases the same repair had been asked for dozens of times.

`tools/evaluate_again.py` runs the full product alone on the same seeds, once. World, beliefs, seeds and scoring are the same; the engine is the one thing that changed. The files of the published run stay as they are, and both results are shown side by side. The second run was made by people who had read the first, so it proves the repair and nothing else: no claim against another arm is built on it.

**What the second run showed.** The product alone, seeds and cases as before. First number: published run. Second: after the fix.

| Measure | mixed | power | hardware | large station |
|---|---|---|---|---|
| Right cause at the end, % | 67.8, then 68.6 | 70.7, then 70.1 | 66, then 66.2 | 55.8, then 55.8 |
| Minutes to the last correct belief, if it ends right | 26.2, then 25.5 | 35.8, then 35.9 | 22.2, then 21.2 | 25.6, then 25 |
| Cases closed while a socket was still dead, % | 2, then 1.6 | 1.8, then 0.8 | 2.2, then 1.4 | 2, then 0.7 |
| Technician visits per case | 0.52, then 0.51 | 0.37, then 0.37 | 0.54, then 0.53 | 0.72, then 0.72 |
| Socket-minutes lost per case, min | 335.4, then 336.7 | 514.3, then 515.5 | 232.5, then 232.7 | 899.4, then 899.1 |
| Unsafe steps sent, in all cases | 3, then 0 | 4, then 0 | 6, then 0 | 6, then 0 |
| Sealed faults given a known cause above 0.8, % | 45.5, then 38.6 | 57.4, then 51.1 | 62.1, then 55.2 | 59.3, then 51.9 |

No unsafe step is left in the 1,768 cases. By itself that only excludes a rate above about 2 in 1,000; the repair is also held by tests of its own. The other measures moved by little, in both directions.

Commit `5a013decc9`, `results/product-after-fix.json`. The arms with the technician's numbers halved and doubled were not run again.

## What would make us drop a claim
If current does not beat the word at 10 percent partner error in at least two of three mixes, the headline goes. If the full product loses more socket-minutes than the paper checklist in any mix, the page says so in its first paragraph.
