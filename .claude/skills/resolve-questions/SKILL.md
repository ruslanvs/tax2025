---
name: resolve-questions
description: Work the open venue questions of the 2025 tax pipeline down the ladder in 10-sources/tools/resolve/recipes.csv (OpenStreetMap, Sonnet web search, Fable escalation and elimination, each checked in code) and hand the user only what is left. Use when asked to resolve, verify or research open questions, venues or locations.
---

# Resolve open questions

The ladder per kind is `10-sources/tools/resolve/recipes.csv`. Code runs the deterministic steps and
checks every model answer (`resolve.py`); models only propose. Never write a venue row yourself:
an accepted value reaches `10-sources/shared/manual-venues.csv` only through `resolve.py apply`
or `resolve.py answer`.

1. `python3 10-sources/tools/resolve/resolve.py osm` (step 1 for every open venue, deterministic).
2. `python3 10-sources/tools/resolve/resolve.py questions --json > $CLAUDE_JOB_DIR/tmp/questions.json`
   (or the session scratchpad). Skip a question whose attempts already hold that step with the same
   input hash: a model is never asked twice with the same inputs.
3. Web step (venue-address step 3, venue-evidence step 2): fill `prompts/venue-address-3.md` per
   question (`{question}`, `{inputs}`, `{city}`, `{key}`, `{name}` = the counterparty, `{step}` = the
   recipe's step for the question's kind), two or three questions per Sonnet agent
   (`model: sonnet`), all agents in one message. Each agent writes one JSON list to a file in tmp.
4. `resolve.py apply <file>` for each file. It logs every attempt in `attempts.csv`
   (accepted / candidates / failed / blocked, with the recipe's prompt) and writes only what
   passes: the page fetches and carries the venue's name as a phrase and the quote with the street
   number and street name; the address geocodes to a door in the city (Census, then Nominatim with
   a house number, then an OpenStreetMap object at a receipt photo's GPS); every receipt photo lies
   within 150 m. The proposal's method and model must be the recipe's for that step. A venue with a
   paired receipt but no photo GPS is held as `candidates`: read the receipt, and if it prints the
   address record it as basis `document` (a receipt beats the web). Each accepted row is written
   before its attempt is logged, so an interrupted run leaves no orphan.
5. Escalation (venue-address step 4, venue-evidence step 3): for each question whose web step failed
   or was blocked, fill `prompts/venue-address-4.md` with the rejected attempt as `{attempts}` and
   send them to one Fable agent (`model: fable`). Apply its file the same way.
6. chain-branch: fill `prompts/chain-branch-3.md` with the step 1 candidates as `{attempts}` and send
   it to Fable. `apply` additionally requires the identifier to occur literally in the card
   descriptors and on the surviving branch's page, to be more than the venue's name, the city or a
   payment prefix (TST, SQ, PY, PAR), and exactly one surviving candidate.
7. Tool gap: if three or more questions fail for the same missing capability (a geocoder that does
   not know a kind of address, a site that blocks curl), propose the tool to the user in one line;
   build it only on a yes.
8. Regenerate what rests on venues: `python3 10-sources/tools/draft_local_trips.py`, then stage 50
   (`python3 50-totals/totals.py`); rerun the drafter after any venue change, coordinates included
   (stage 50 catches changed names, addresses and questions, not moved coordinates). If business miles changed, update the FasTrak rule's formulas
   (stage 50 names the expected fraction) and rerun stages 40, 50 and 60.
9. Report: how many questions each step settled, then
   `python3 10-sources/tools/resolve/resolve.py remainder`, the numbered list for the user. The user
   answers by number ("3: 1100 S Coast Hwy, Laguna Beach, CA, 92651", "5: skip", or a Google Maps
   link); record each by its key, never the number, with
   `resolve.py answer "<key>" "<address>" [maps-link]` (basis user, today's date, the door from the
   geocoder or the link's pin), then step 8. A "skip" has no resolver command: it means the venue's
   meals are not offsite sessions, so they get a stage 40 rule (`not-relevant`, or a tx_id rule) and
   the venue row is deleted, as Sajj, Fonda Moderna and Spa Food House were on 2026-10-18.

Stopping rule: if fewer than half of the venue questions settle without the user, stop building and
finish the rest by hand with the user.
