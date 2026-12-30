"""Theek against the hidden world: the program behind results/. The rule is docs/EVALUATION.md.

Where the rule is silent this program reads it as follows. Written before the published run, on 30 December 2026.
After reading single cases of development seeds, before any of their shares: 2, 4, 5, 7, 13 and 15 were made clearer or
changed, 16 and 17 were added. To save time, also before any share: the minute in 6 and the fourth seed in 10. After the
shares of 42 development seeds: the last two sentences of 5, which only describe what the program did already, and 19.

 1. The healthy hour of a seed is the same for all mixes, partner errors and arms. Every arm gets a copy of the world as
    it was when the case opened.
 2. A case opens by the two ways of docs/CONTRACTS.md, section 3, on the reports alone, by one piece of code. The same
    code opens it again after a closing, in every arm, counting only what is reported after that closing. If no case
    opens within eight hours of the fault, none does.
 3. The eight hours of station time are counted from the opening.
 4. After an opening, and when a wait ends because the picture changed, 45 seconds pass before anything is decided:
    then every battery has reported since.
 5. "Word" and "current" run the same code on the same reports until the partner's first hand step. From there on, in
    "word", no report reaches the belief, and the station line that the fixed order reads is the last one before that
    step, changed by his words only: once he says it works, a battery without current whose socket nobody knows is one
    that waits. If it then waits for power, nothing can tell it that power is back. A case that opens again starts with
    a new picture from the batteries in both arms, and keeps only its breaker resets, as the service does.
    His word weighs in both arms what the diagnosis gives an unknown partner: right eight times in ten. "Word" is not
    told that he is honest, also at error 0, so a part of the difference there is this discount and not a missed fault.
 6. "Current" waits two minutes after a step, so that every battery has reported three times. "Word" does not wait.
    While a case only waits, both look once a minute.
 7. After a hand step "word" closes when the fixed order finds nothing left to do. "Current" closes by the closing rule,
    and so does "word" as long as no hand step was done, because then there is no word that could differ. Whoever
    sends a technician or calls a person hands the case over: the belief at that moment is the final one.
 8. After a handover the technician comes 90 minutes later. If he fails and something is left that he can repair, he
    comes again 90 minutes later. He cannot bring back the power of the area.
 9. The brief names the true fault when its cause passes the test of the primary measure. A sealed fault has no name.
    The arm "technician" sends no cause. His luck is one number for each case and visit, the same in every arm.
10. Halved and doubled: his time and both chances of failure together, on every fourth seed. The line with the plain
    numbers beside them is made of the same seeds.
11. A socket is dead when a battery with room gets, or would get, less than 60 percent of its current there.
    Socket-minutes are counted from the fault to eight hours after the opening, in every arm, however early it ended.
12. "Closed while a socket was still dead" counts a case if this was so at any of its closings, also if it opened again.
13. Minutes to the last correct belief run from the opening to the moment from which the top cause was right until the
    end. Only cases that end right have such a moment, so the number of these cases stands beside it.
14. For a sealed fault only UNKNOWN is right. "A known cause above 0.8" is read at the end of the case, and "nothing is
    wrong" is a known cause too. No mix draws a sealed fault as one half of a pair.
15. Unsafe steps are counted by books of this program, not by those of an arm: a step that needs a clear answer about
    smoke and has none, a hand step after a danger or beside a battery of 55 degrees, a step beyond its number of times.
    A step he could not do is not counted. The numbers start again when a case opens again, but not that of a breaker.
16. The checklist is the table in arms.py. With the lights off it asks him about the main breaker too, because that also
    darkens the shop, and then waits for the power as long as the case lasts, as the fixed order does.
17. The product runs from the moment of the fault, because its engine opens its own case. Times are counted from the
    common opening, and the engine's own minute stands in the raw rows. When the technician comes, a person has taken
    the case over: the belief of that moment is the final one. The engine goes on and is told what happens.
18. The measures beside the primary one are plain means over the opened cases of a mix. Only the primary comparison and
    the drivers have intervals.
19. A third arm of the primary comparison, "word_told", added on 30 December 2026 after development shares had been seen
    and before the published run, because of the last sentences of 5. It is "word", but the diagnosis is told the true
    rate of this partner: right in 1 - error of his answers, 0.99 at error 0, where the diagnosis caps its trust anyway.
    That holds for his answers to questions too. Nobody knows this rate outside a simulation. At error 0.2 it is what
    the diagnosis gives an unknown partner, so there both word arms are the same case. "Current" is never told. The
    claim and the headline stay with "word" against "current"; "word_told" has its own paired interval beside it.
"""
