# Project memory for Claude (tracked, human-readable)

This file is the only memory for this project. Everything Claude should
remember between sessions goes here, in git, where you can read and edit it.
Do not use any memory directory outside the repository.

## Working agreements

- `US_Taxes/2024/Data_Processing` is a reference for intent only, never for
  implementation. The 2025 project is built fresh and kept lean.
- The numbered folders are the pipeline, one folder per stage: `10-sources`
  (inputs, written once) -> `20-unified-transactions` -> `30-counterparties`
  -> `40-classification` -> `50-totals`. A stage folder holds its script, its hand-maintained inputs
  (named with `manual-`) and what it generates (everything else). Each stage
  reads only `10-sources` and earlier stages. Nothing writes into `10-sources`
  except you and the one-time tools in `10-sources/tools/`.
- Downloaded bank CSVs always win. Statement-derived rows only fill dates the
  export does not cover, are generated once, named
  `<account>__from-statements__<first>_<last>.csv`, reviewed and committed.
- Classify transactions relevant to the tax return; everything else gets the
  single class `not-relevant` (no personal taxonomy). Blank = not reviewed yet.
- Donations come from the transaction data like everything else; receipts in
  `10-sources/shared/donation-receipts/` are support. `manual-donations.csv`
  is only for donations with a receipt but no bank line. The totals stage
  reconciles both.
- Deterministic processing; scripts stop with an error instead of guessing.
- Exception by design: overlap between statement fills and exports is not
  policed by code beyond a date-range check and a printed date+amount
  comparison. Validating it (including weekend-shifted loan payments near the
  boundary) is an agentic cross-check: when fills or exports change, compare
  the tool's printed comparison, the unify log and the fill files by hand.
- Do not commit unless asked.
- When asked whether any classification is left: run the three stage scripts
  and quote the last line of stage 3. `Classification OPEN` lists what remains
  (unreviewed rows, unclear rows, TODO notes, warnings); `COMPLETE` means the
  rules are depleted and stage 5 can be trusted. Also glance at the stage 1
  log for accounts with no data or ranges that stop before year end. Details
  in README "When is classification done?".

## Decisions log

- 2026-10-12: Stage 1 built: `20-unified-transactions/unify_transactions.py`
  -> `unified-transactions.csv` + `.log` in the same folder. Signed amounts from the account's
  view, `source_kind` = export/statement/manual, `tx_id` = SHA-1 of account
  folder + raw row cells + duplicate counter (stable across re-exports).
- 2026-10-12: Export gaps filled from PDF statements with
  `10-sources/tools/extract_statement_transactions.py` (needs `pdftotext`):
  BofA card 6451 (no export; 12 payment rows, 0% promo balance, no purchases),
  Citi checking 7055 Jan 2 - Apr 8 (177 rows), savings 7068 (6), loan 3314 (3).
  Overlap with exports matched exactly for checking and savings; the loan
  differs only in two dates (statement uses the scheduled 16th, export the
  weekend posting day).

- 2026-10-12: Structure settled on one folder per stage (see README). Earlier
  `20-work`, `30-scripts`, `40-interim`, `40-outputs` and the empty template
  folder `20-work/filing` are gone; top-level `Medical/` receipts moved to
  `10-sources/shared/receipts/medical/`; `.gitignore` ignores `.DS_Store`.

- 2026-10-13: Review follow-up: strict money parsing (whole cents only),
  status columns enforced, zero amounts get empty direction, Tower FCU uses the
  effective date as `date`, `tx_id` now includes owner and hashes a JSON list
  (all ids changed once; nothing referenced them yet), run timestamp kept out
  of the tracked log, BofA parser requires a printed total per section and
  accepts purchase dates before the cycle start. Overlap validation stays
  manual by decision (see agreements).

- 2026-10-13: Stage 2 `30-counterparties/` added: regex rules in
  `manual-counterparty-rules.csv` give each row a normalized `counterparty`
  (business or person only, no city; our own accounts for transfers). Rules
  must agree or the run fails; unmatched rows sort first. First batch of ~380
  rules names 95% of rows; the rest are personal one-offs. Unified list now
  sorted with chronological intra-day order (unsorted exports are an error).
  Cold review follow-up: patterns used verbatim (whitespace rejected), dupes
  keyed case-insensitively per account,
  transfer and bucket naming conventions written into README.

- 2026-10-13: Stage 3 `40-classification/` built: closed class list
  (`manual-classes.csv`, 55 classes from 2024 with TurboTax names and form
  lines, plus `not-relevant` / `unclear` review markers), rules keyed by exact
  counterparty with optional pattern / account / direction refinements and
  per-person business shares, overrides by `tx_id`. First cut of 329 rules
  from 2024 intent: 964 tax-relevant rows, 1054 not relevant, 431 excluded,
  292 unclear, 321 unreviewed.
- 2026-10-13: Rules unified: one file, one shape (five optional predicates
  counterparty / pattern / account / direction / tx_id), one principle: the
  most specific matching rule wins (predicate count; tx_id outranks all; a
  counterparty rule wins ties; remaining ties must agree or error). The
  separate overrides file is gone; `class_rule` in the output renders the
  winning rule's predicates with values. Verified identical classes to the
  tiered version before switching.
- 2026-10-13: `10-sources/tools/export_mail_mailbox.js` (JXA) exports an
  Apple Mail mailbox tree as `.eml`. Yahoo `Expenses/2025` (239 expenses + 13
  donations) exported into `00-inbox/email-receipts/`, names verified against
  each file's Subject and Date headers and MIME boundary. Mail's cache for
  the `donations` mailbox was stale: the first export had five files with the
  right headers but another message's body, a later run returned whole wrong
  messages. Mailbox > Rebuild in Mail fixed it; the five files were replaced
  from a post-rebuild export and all 252 now pass. The tool verifies headers
  and boundary and stops on a mismatch. Emoji are stripped from names because
  Box refuses to sync them.

## Facts for later stages

- Citi loan 3314 statement of 2026-01-27 states $3,458.37 interest paid in 2025.
- Citi exports cover only the last 18 months; download them early next year.

## Next steps

1. Review counterparty names with the user; add rules for anything that
   matters from `unmatched-descriptions.csv`.
2. Review `40-classification/classified-transactions.csv` with the user top
   to bottom: unreviewed (321 rows, mostly unmatched descriptions and persons
   paid by Zelle), then the `unclear` questions (international wires, Fullscript
   and Dandelion payouts, Apex Energetics, foreign trips, Islamic Center,
   T-Mobile shares), then confirm the 2024-derived business rules (hotels and
   cafes 50/50, card interest as business).
3. `50-totals/`: numbers for TurboTax, donations reconciled with receipts and
   `manual-donations.csv`.
