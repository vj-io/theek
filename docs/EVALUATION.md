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

## A second run of the product, after a fix (rule written before that run)
The published run was read when its 500 main cases were finished. The headline does not use the engine. The product does, and it broke a rule: it sent 13 unsafe steps in 10 of 1,474 cases, and "must be 0" stands above. All ten were replayed and have one cause. The partner had said "no smoke" once; the case was closed by current and watched; a technician came and said "done"; and then the engine asked the partner to touch something on that old answer. Two things were changed in `src/theek/engine.py`, each with a test that failed before:
- An answer about smoke ends after 30 minutes, after a technician was there and after the control room hands a case back. Then the partner is asked again before the next touch.
- After two proven repairs that did not last, the partner is asked for nothing more until the technician arrives. In a few cases the same repair had been asked for dozens of times.

`tools/evaluate_again.py` runs the full product alone on the same seeds, once. World, beliefs, seeds and scoring are the same; the engine is the one thing that changed. The files of the published run stay as they are, and both results are shown side by side. The second run was made by people who had read the first, so it proves the repair and nothing else: no claim against another arm is built on it.

## What would make us drop a claim
If current does not beat the word at 10 percent partner error in at least two of three mixes, the headline goes. If the full product loses more socket-minutes than the paper checklist in any mix, the page says so in its first paragraph.
