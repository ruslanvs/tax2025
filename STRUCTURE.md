```text
2025/
├── README.md                      project intent, workflow, conventions
├── CLAUDE.md                      Claude's memory for this project: agreements, decisions, next steps
├── STRUCTURE.md
├── .gitignore                     .DS_Store
├── 00-inbox/                      files awaiting sorting
├── 10-sources/                    everything the pipeline reads; written once, never generated
│   ├── tools/
│   │   ├── extract_statement_transactions.py   one-time: fills export gaps from PDF statements
│   │   ├── export_mail_mailbox.js              one-time: exports an Apple Mail mailbox as .eml receipts
│   │   ├── draft_trips.py                      one-time: drafts manual-trips.csv from the hotel stays (Nominatim + OSRM via curl)
│   │   └── import_receipt_photos.py            one-time: files photographed receipts as compressed copies + photos.csv (exiftool, ImageMagick)
│   ├── ruslan/ | elisa/ | shared/
│   │   ├── accounts/<institution-kind-last4>/
│   │   │   ├── csv/                   downloaded bank export (always used as-is)
│   │   │   ├── statements/            PDF statements (evidence)
│   │   │   └── csv-from-statements/   only where the export has a gap; produced once by tools/
│   │   ├── manual-transactions.csv   transactions found in neither export nor statement fill
│   │   ├── manual-stays.csv       (shared) hotel stays booked directly, for the trips draft
│   │   ├── manual-trips.csv       (shared) driven legs of business trips, drafted once by tools/draft_trips.py
│   │   ├── tax-forms/             W-2, 1099, 1095, ...
│   │   ├── receipts/              supporting evidence for specific transactions (e.g. receipts/medical/)
│   │   │   ├── email/             receipts exported from Mail, filed by whose expense they are
│   │   │   ├── expedia/           (shared) receipts downloaded from Expedia, <check-in>__<itinerary>__<hotel>.pdf
│   │   │   ├── photos/            (shared) photographed receipts, compressed with EXIF kept, <date taken>__<name>.jpg
│   │   │   ├── photos.csv         (shared) one row per photo: time taken, GPS, device, sizes, original SHA-1
│   │   │   └── trips/<yyyy-mm-place>/  folios, paper receipts and tickets of one trip
│   │   ├── donation-receipts/     (shared) support for donations found in the transaction data
│   │   └── manual-donations.csv   (shared) donations with a receipt but no bank line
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
│   ├── manual-classification-rules.csv  hand-maintained: predicates (counterparty, pattern, account, direction, tx_id) -> class, formulas (=amount*0.5)
│   ├── manual-receipts.csv        hand-maintained (first draft by Claude): receipt file -> tx_id, with amount, item, note
│   ├── manual-notes.csv           hand-maintained: free-form notes for the record, per transaction and/or receipt file
│   ├── manual-links.csv           hand-maintained (first draft from the evidence): tx_id -> related_to, relation fee-of / refund-of; the class is derived
│   ├── classify_transactions.py
│   ├── classified-transactions.csv   generated: the review file, review columns + class, formulas and amounts, receipt, notes
│   ├── classified-transactions-by-date.csv  generated: same rows sorted by date, then counterparty
│   ├── unreviewed-counterparties.csv generated: what still has no class
│   ├── receipts.csv               generated: every receipt row, paired or not, with its transaction beside it
│   ├── relevant-without-receipt.csv  generated: tax-relevant rows above their class's receipt_from with no receipt, by class then vendor total
│   └── classification.log         generated: the verdict, every TODO rule with its note, warnings
└── 50-totals/                     stage 50
    ├── totals.py
    ├── business-by-person.csv        generated: one row, each person's business total
    ├── business-by-category.csv      generated: business spend per TurboTax category
    ├── business-by-subcategory.csv   generated: one row per business class with its form line
    ├── business-by-counterparty.csv  generated: business spend per class and counterparty, with each person's amount
    ├── donations-by-counterparty.csv generated: donations per charity, with receipt and manual-donation counts
    ├── medical-by-counterparty.csv   generated: medical spend per class and provider (first cut)
    ├── deductions-by-counterparty.csv generated: the other deduction classes (rent, car registration) with the rows' notes
    ├── transfers-net.csv             generated: excl-transfer rows netted per counterparty (should be zero)
    ├── mileage-by-trip.csv           generated: miles per trip with each person's share
    ├── mileage-by-person.csv         generated: miles per person (TurboTax applies the rate)
    └── totals.log                    generated: PROVISIONAL or FINAL, transfer and trip warnings
```

Inside a stage folder, files a human edits carry `manual-` in the name; everything
else is generated by that stage's script.
