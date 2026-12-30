# Theek: rules for everyone who works in this repository

Theek is our HackSmart 2.0 entry for statement 3, "Station Back in Service": an agent that takes a battery-swap station from the first sign of a fault to a repair that has been measured. "Theek hai" means "it is fine". **"Theek hai" is not a measurement.**

Read `docs/PRD.md`, `docs/CONTRACTS.md` and your own spec in `docs/spec/` before you write code. If the code and a document disagree, say so; do not pick silently.

## Rules that never bend
1. **The battery is the meter.** The product may use only what batteries report (time, station, current, voltage, charge, temperature) and what people tell it. It never sees the world's truth: `src/theek` must not import `world`, call its API, or read its files. A test enforces it.
2. **His word is weak evidence, current is strong evidence.** Ask the partner to do something and read the result from a battery. A case closes only on current that was measured, in a battery that has room to charge. A full battery draws nothing, so it proves nothing.
3. **Safety is code, not a prompt.** Partner actions come from `src/theek/catalogue.yaml` and nowhere else. No covers, no wires, no bypass, one breaker reset. Smoke, smell, swelling, sparks, water or a shock stop everything; only a person in the control room lifts that. A danger that was only heard, not tapped, is asked back once by tap, because speech is misheard.
4. **A language model may listen and phrase. It never decides, never adds an action, never closes a case.** Everything works without one and without a network.
5. **Unknown is an answer.** When nothing fits, say so and send a technician. Never name a cause with more confidence than the evidence gives.
6. **Numbers are measured or marked.** Every number on a screen, in the README or in the film comes from a file in `results/` or from a cited source. Simulated is called simulated. No fault mix, downtime or repair time of Battery Smart is public: ours are assumptions and we say so.
7. **No personal data.** Drivers, partners and technicians are invented codes. No real supplier or person is named. No secret in the repository.

## Style
- Least code that works. Standard library before a dependency. No abstraction with one user, no option nobody asked for.
- Python 3.12, `uv`, ruff, type hints on public functions. TypeScript strict. Tests next to the behaviour they protect; a test that cannot fail is not a test.
- Plain English in code comments, documents and commits: short sentences, no hype words, no em dashes. Interface text exists in Hindi and English, both short enough to be spoken.
- Commit only files you own, by explicit path. Never `git add -A`, never `git stash`. End commit messages with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
- Ports: app 8000, world 8020, web dev server 5180. Do not touch any other port or process on this machine.
