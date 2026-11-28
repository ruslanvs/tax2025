```text
2025/
├── README.md                      project intent, workflow, conventions
├── CLAUDE.md                      Claude's memory for this project: agreements, decisions, next steps
├── STRUCTURE.md
├── .gitignore                     .DS_Store, __pycache__/, /notes.txt
├── notes.txt                      personal scratch notes, git-ignored
├── .claude/skills/resolve-questions/  the runner: works the open venue questions down 10-sources/tools/resolve/recipes.csv
├── 00-inbox/                      files awaiting sorting
├── 10-sources/                    everything the pipeline reads; never written by a stage (the tools in tools/ draft some of it)
│   ├── tools/
│   │   ├── extract_statement_transactions.py   one-time: fills export gaps from PDF statements
│   │   ├── export_mail_mailbox.js              one-time: exports an Apple Mail mailbox as .eml receipts
│   │   ├── draft_trips.py                      one-time: drafts manual-trips.csv from the hotel stays (Nominatim + OSRM via curl)
│   │   ├── draft_local_trips.py                draft: manual-local-trips.csv from the biz-meals lines and manual-venues.csv
│   │   ├── import_receipt_photos.py            one-time: files photographed receipts as compressed copies + photos.csv (exiftool, ImageMagick)
│   │   └── resolve/                            open venue questions: questions.py (what is open, the session days), whereabouts.py (who was away when: absences and driven trips as one calendar), resolve.py (OSM step, checks, remainder), recipes.csv, prompts/, attempts.csv
│   ├── ruslan/ | elisa/ | shared/
│   │   ├── accounts/<institution-kind-last4>/
│   │   │   ├── csv/                   downloaded bank export (always used as-is)
│   │   │   ├── statements/            PDF statements (evidence)
│   │   │   ├── csv-from-statements/   only where the export has a gap; produced once by tools/
│   │   │   └── misc/                  other evidence for the account (e.g. a lender's tax-information screenshot)
│   │   ├── manual-transactions.csv   transactions found in neither export nor statement fill
│   │   ├── manual-stays.csv       (shared) hotel stays booked directly, for the trips draft
│   │   ├── manual-trips.csv       (shared) driven legs of business trips, drafted once by tools/draft_trips.py
│   │   ├── manual-local-trips.csv (shared) drives home -> local offsite sessions -> home, written by tools/draft_local_trips.py
│   │   ├── manual-venues.csv      (shared) one address per offsite venue, for the local drives
│   │   ├── manual-away.csv        (shared) who was away from home when and where, flown trips included, with the file that dates it
│   │   ├── manual-loan-interest.csv (shared) each loan's interest for the year from the lender, its class and formulas
│   │   ├── manual-home-office.csv (shared) each office's area and the home's total area (Form 8829)
│   │   ├── manual-vehicle.csv     (shared) the car's odometer readings and commuting miles, backed by vehicle/
│   │   ├── vehicle/               (shared) the odometer photo, a compressed copy with EXIF kept
│   │   ├── tax-forms/             W-2, 1099, 1095, ...
│   │   ├── receipts/              supporting evidence for specific transactions (e.g. receipts/medical/)
│   │   │   ├── email/             receipts exported from Mail, filed by whose expense they are
│   │   │   ├── expedia/           (shared) receipts downloaded from Expedia, <check-in>__<itinerary>__<hotel>.pdf
│   │   │   ├── photos/            (shared) photographed receipts, compressed with EXIF kept, <date taken>__<name>.jpg
│   │   │   ├── photos.csv         (shared) one row per photo: time taken, GPS, device, sizes, original SHA-1
│   │   │   └── trips/<yyyy-mm-place>/  folios, paper receipts and tickets of one trip
│   │   ├── donation-receipts/     (shared) support for donations found in the transaction data
│   │   ├── manual-donations.csv   (shared) donations with a receipt but no bank line
│   │   ├── stripe/                (elisa) Stripe balance summary (CSV, PDF) and manual-stripe-activity.csv, its transcribed activity table
│   │   └── income/                (ruslan) evidence for income received outside our accounts (the customer's statement for the Apple proceeds)
├── 20-unified-transactions/       stage 20
│   ├── unify_transactions.py      10-sources -> unified-transactions.csv
│   ├── unified-transactions.csv   generated
│   └── unified-transactions.log   generated: per-file counts and ranges, notes, warnings about coverage
├── 30-counterparties/             stage 30
│   ├── manual-counterparty-rules.csv  hand-maintained: description pattern -> counterparty name
│   ├── name_counterparties.py
│   ├── transactions-by-counterparty.csv   generated: review columns + counterparty, sorted for review
│   ├── unmatched-descriptions.csv         generated: what still needs a rule
│   └── counterparties.log                 generated: what the run printed
├── 40-classification/             stage 40
│   ├── manual-classes.csv         hand-maintained: allowed classes and the TurboTax line each feeds
│   ├── manual-classification-rules.csv  hand-maintained: predicates (counterparty, pattern, account, direction, tx_id) -> class, formulas (=amount*0.5; deductible_formula for the deductible part of a deduction line)
│   ├── manual-receipts.csv        hand-maintained (first draft by Claude): receipt file -> tx_id, with amount, item, note
│   ├── manual-notes.csv           hand-maintained: free-form notes for the record, per transaction and/or receipt file
│   ├── manual-links.csv           hand-maintained (first draft from the evidence): tx_id -> related_to, relation fee-of / refund-of / part-of; the class is derived
│   ├── classify_transactions.py
│   ├── classified-transactions.csv   generated: the review file, review columns + class, formulas and amounts, receipt, notes
│   ├── classified-transactions-by-date.csv  generated: same rows sorted by date, then counterparty
│   ├── unreviewed-counterparties.csv generated: what still has no class
│   ├── receipts.csv               generated: every receipt row, paired or not, with its transaction beside it
│   ├── relevant-without-receipt.csv  generated: tax-relevant rows above their class's receipt_from with no receipt, by class then vendor total
│   └── classification.log         generated: the verdict, every TODO rule with its note, warnings
├── 50-totals/                     stage 50
    ├── totals.py
    ├── manual-open-items.csv         hand-maintained: open items no input row owns (a missing account, a reconciliation, a CPA question), with kind and money at stake; a row goes when settled
    ├── business-by-person.csv        generated: one row, each person's business total
    ├── business-by-category.csv      generated: business spend per TurboTax category
    ├── business-by-subcategory.csv   generated: one row per business class with its form line
    ├── business-by-counterparty.csv  generated: business spend per class and counterparty, with each person's amount
    ├── donations-by-counterparty.csv generated: donations per charity, paid and deductible, with receipt and manual-donation counts
    ├── medical-by-counterparty.csv   generated: medical spend per class and provider, paid and deductible (first cut)
    ├── deductions-by-counterparty.csv generated: the deduction classes without a report of their own (today the car registration; no rule uses ded-rent): paid, deductible, the rows' notes
    ├── business-income-by-counterparty.csv generated: business income per counterparty and person (Schedule C line 1)
    ├── transfers-net.csv  generated: transfers, card and loan payments netted per class and counterparty (should be zero)
    ├── mileage-by-trip.csv           generated: miles per trip with each person's share
    ├── mileage-by-person.csv         generated: Schedule C Part IV per person: business, commuting, other, total miles
    ├── whereabouts.csv               generated: the calendar the checks use, one row per person and absence (manual-away.csv and the driven trips)
    ├── open-questions.csv            generated: every open item in one list by severity (inconsistencies found in code, missing data incl. manual-open-items.csv, drafts), with the money at stake
    └── totals.log                    generated: PROVISIONAL or FINAL, transfer, trip, loan and vehicle lines
└── 60-turbotax/                   stage 60: the stage 50 figures in the shape TurboTax's screens take them
    ├── turbotax.py
    ├── expenses-ruslan.csv / expenses-elisa.csv  generated: the expense upload summary per person (no home office, no mileage)
    ├── home-expenses.csv             generated: the whole home's expenses in the six fields of the home office screen
    ├── mileage-by-person.csv         generated: a copy of stage 50's file for the vehicle section
    └── turbotax.log                  generated: upload + home office vs the business total, stage 50's verdict
```

Inside a stage folder, files a human edits carry `manual-` in the name; everything
else is generated by that stage's script.
