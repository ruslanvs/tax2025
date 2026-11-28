# Project memory for Claude (tracked, human-readable)

This file is the only memory for this project. Everything Claude should
remember between sessions goes here, in git, where you can read and edit it.
Do not use any memory directory outside the repository.

## Working agreements

- `US_Taxes/2024/Data_Processing` is a reference for intent only, never for
  implementation. The 2025 project is built fresh and kept lean.
- The numbered folders are the pipeline, one folder per stage: `10-sources`
  (inputs, written by you and the tools, never by a stage) -> `20-unified-transactions` -> `30-counterparties`
  -> `40-classification` -> `50-totals` -> `60-turbotax`. A stage folder holds its script, its hand-maintained inputs
  (named with `manual-`) and what it generates (everything else). Each stage
  reads only `10-sources` and earlier stages. Nothing writes into `10-sources`
  except you and the tools in `10-sources/tools/`: the one-time ones
  (statement fills, the trips draft, the photo import) and the repeatable
  ones, which rewrite what they draft and are rerun on purpose
  (`draft_local_trips.py` rewrites `manual-local-trips.csv`, `resolve.py`
  edits `manual-venues.csv` and appends its `attempts.csv` log).
- Downloaded bank CSVs always win. Statement-derived rows only fill dates the
  export does not cover, are generated once, named
  `<account>__from-statements__<first>_<last>.csv`, reviewed and committed.
- A transaction's year is its record date (cash method; the date the
  export gives: the bank's posting date for bank accounts, the
  transaction date where a card export gives one). A December charge the bank records in January belongs to
  the next year, in both directions; a line a prior year's return actually
  deducted by its receipt date would get a `tx_id` rule making it
  `not-relevant` here (none so far: 2024 took the standard deductions).
- A transaction that belongs to another (a fee, a refund) is a row in
  `40-classification/manual-links.csv`, not a rule: stage 40 derives its
  class from the related transaction. Relations are a closed list, each
  validated and acted on; a relation nobody acts on is a note.
- Classify transactions relevant to the tax return; everything else gets the
  single class `not-relevant` (no personal taxonomy, private money with
  individuals included). Blank = not reviewed yet.
- Donations come from the transaction data like everything else; receipts in
  `10-sources/shared/donation-receipts/` are support. `manual-donations.csv`
  is only for donations with a receipt but no bank line. The totals stage
  reconciles both.
- Deterministic processing; scripts stop with an error instead of guessing.
- One note per thing, where its key lives: a transaction with a tx_id rule
  is annotated in that rule's note (formula and reasoning together), any
  other transaction or a receipt file in
  `40-classification/manual-notes.csv`, and a `manual-receipts.csv` row
  says only what the pairing needs. None of it goes into this file, which
  keeps decisions and project state.
- Exception by design: overlap between statement fills and exports is not
  policed by code beyond a date-range check and a printed date+amount
  comparison. Validating it (including weekend-shifted loan payments near the
  boundary) is an agentic cross-check: when fills or exports change, compare
  the tool's printed comparison, the unify log and the fill files by hand.
- Do not commit unless asked.
- When asked whether any classification is left: run the three stage scripts
  and quote the last line of stage 40. `Classification OPEN` lists what remains
  (unreviewed rows, unclear rows, TODO notes, warnings); `COMPLETE` means the
  rules are depleted and stage 50 can be trusted. Also glance at the stage 20
  log for accounts with no data or ranges that stop before year end. Every
  stage's log is tracked; README "Where the open items live" lists where
  each kind of open item shows up.

## Decisions log

- 2026-10-12: Stage 20 built: `20-unified-transactions/unify_transactions.py`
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

- 2026-10-13: Stage 30 `30-counterparties/` added: regex rules in
  `manual-counterparty-rules.csv` give each row a normalized `counterparty`
  (business or person only, no city; our own accounts for transfers). Rules
  must agree or the run fails; unmatched rows sort first. First batch of ~380
  rules names 95% of rows; the rest are personal one-offs. Unified list now
  sorted with chronological intra-day order (unsorted exports are an error).
  Cold review follow-up: patterns used verbatim (whitespace rejected), dupes
  keyed case-insensitively per account,
  transfer and bucket naming conventions written into README.

- 2026-10-13: Stage 40 `40-classification/` built: closed class list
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

- 2026-10-13: Email expense receipts filed by owner into
  `10-sources/<owner>/receipts/email/` using 2024's `rules_manual.csv` shares
  as the guide (1/0 -> ruslan, 0/1 -> elisa, split between the two or
  household -> shared). Final count: 78 ruslan (AWS, Auth0, Anthropic, Box,
  Namecheap, Apple developer and services, Hello Interview, LeetCode, Costco
  membership, Incorporating Services, Armil Velos SEO, TurboTax, 1Password,
  Cursor, Zed, Brave, Cloudflare, AbeBooks DDIA book, Micro Center), 4 elisa
  (elisasalamova.com and cakepossible.com domains, stamp layout), 156 shared
  (utilities, Cox, T-Mobile, SST and Tower loans, Expedia and hotels, Spirit
  and flydubai, Uber and Lyft, parking, cafes, Dr. Breen, ActBlue). The
  2025-01-30 CAIR-LA summary went to `donation-receipts/` (now 14 files).
  User decisions after the first pass: Micro Center 2025-09-07 is Ruslan's
  only for the TP-Link powerline adapter (tx_id rule, share 0.5455 of the
  pre-tax subtotal); cakepossible.com (Namecheap renewal 2025-07-13) is
  Elisa's, like elisasalamova.com; both Elisa domains have tx_id rules with
  elisa_share 1 over the Namecheap default. HAY CONEXION ($2.50
  stamps-maker.com stamp layout download, bank line STAMPS-MAKER.COM) is
  Elisa's,
  under the new class `biz-other-misc` (Schedule C line 27a, one-off items
  that fit no other subcategory). `00-inbox/email-receipts/` is now empty
  and gone.

- 2026-10-14: Receipts stage built inside stage 40: `manual-receipts.csv`
  (`receipt,date,vendor,amount,item,tx_id,note`, one row per receipt and
  transaction pair) validated by `classify_transactions.py`, which adds a
  `receipt` column to both classified outputs and writes
  `receipts.csv` and `relevant-without-receipt.csv`. The
  draft was generated once from the 252 .eml files with scratch scripts
  (amount within -10..+35 days of the email plus a vendor check; Expedia by
  itinerary number in the bank description; Uber and flydubai by AED to USD
  at ~0.272; AWS invoices by month since the email has no amount): 261 rows,
  237 pairings with 191 transactions, 24 receipts without a bank line (10 SST
  and 1 Tower statement notices, 3 receipts for 2024 donations, 2 SoCalGas
  bills and 2 SCE credit balances with no debit, 1 SCE rate notice, 1
  Cloudflare correspondence, 4 December bills paid in January 2026). The
  Jan 1 Expedia email has an empty body in the export (paired by itinerary
  number). Casa de Onda named on the way (user: biz-meals 50/50). A receipt
  is not a decision: classes still come from rules only.
- 2026-10-14: `manual-classes.csv` gained `receipt_from`, the amount from
  which a class expects a receipt (blank = never): 75 for most business
  expenses (IRS $75 rule, Pub 463), 0 for lodging and medical, 250 for
  donations, blank for income, taxes paid, rent, loan and card interest,
  mileage, customer refunds (Stripe record). `relevant-without-receipt.csv`
  applies it and sorts by class order, counterparty total desc, date: 149
  rows instead of 840. Cold review 2026-10-14 added: missing receipts file
  is an error, transaction date must be within -10..+40 days of the receipt
  (`date differs:` escape), a differs-prefix with no difference is an error.
- 2026-10-14: .eml beats a PDF export of an email as the source of record:
  it keeps exact headers, both bodies and the attachments byte for byte and
  parses with the stdlib; a PDF is a render for humans. Extract attachments
  on demand instead of exporting PDFs by hand.

- 2026-10-14: Trip receipts moved out of the inbox and paired: the July
  California trip (24 files: Shashi and Hyatt folios, two Expedia receipts,
  restaurant PDFs and photos, parking, a Lyft ride) is Elisa's by the
  user's decision (the lines are on the shared Citi card and the hotel rules
  still split 50/50, so the owner folder is not derived) at
  `elisa/receipts/trips/2025-07-california/`; the Spain trip (Sofitel
  Barcelona folio in EUR, the Citi screenshot of that charge, Turkish
  Airlines e-ticket and booking pages) is shared at
  `shared/receipts/trips/2025-07-spain/`. All 29 rows pair with a bank line
  (the three identical $205.46 Shashi charges are assigned to the three
  folios arbitrarily; Little Arabia's card charge is $4.20 above the
  receipt). Four trip restaurants got stage 30 names on the way (Peasants
  Feast, Yafa, Oz Korean BBQ, Little Arabia), still unclassified. The inbox
  now holds only its README.

- 2026-10-14: Stage 50 `50-totals/totals.py` built: business spend by
  counterparty, by subcategory (= class, with form line) and by category,
  each with `total` and per-person shares (amount x share summed exactly
  per group, rounded once; spend shown positive, refunds negative; the
  rest of total is personal, mostly rent beyond the home office
  percentages), plus `business-by-person.csv` with only the two figures
  that go on the returns (user's choice: no count, no gross); donations by
  counterparty with `with_receipt` and `manual` counts
  (`manual-donations.csv` rows included: 2025 date, whole cents, charity,
  receipt file in `evidence`, no repeat of a bank line); medical by
  counterparty as a first cut, what medical needs is undecided. Unreviewed
  and unclear rows feed nothing; the run prints PROVISIONAL while any exist
  (TODO notes and warnings stay stage 40's verdict). First run: business 747 rows $94,218 spent, Ruslan $26,947,
  Elisa $15,962; donations 7 rows $384; medical 87 rows $22,066; 552 rows
  pending. Cold review 2026-10-14: rounding moved from per transaction to
  per group (per-row half-up had pushed each person $1.35 over the exact
  sum and 50/50 shares over the total); manual donations parsed strictly
  (whole cents, ISO date in 2025, charity and evidence required);
  `transfers-net.csv` added, transfers net to -14,443.52 today, see next
  steps.

- 2026-10-14: Stages are named by their folder number (stage 20, 30, 40,
  50) instead of a separate count that started at 1 for `20-...`; the
  folder name is the stage name, nothing to translate.

- 2026-10-14: 40 Expedia receipts downloaded by the user from the Expedia
  site filed in `shared/receipts/expedia/` as
  `<check-in>__<itinerary>__<hotel>.pdf`, paired by itinerary number; they
  cover every Expedia bank line except the October charge-and-refund pair
  73275912952075, plus the Sofitel Barcelona booking paid at the hotel. The
  user's rule: the download beats the Expedia confirmation email, so the 20
  Expedia .eml receipts were removed. Second rule: a file byte-identical to
  an attachment of a filed email is a copy and goes (the three loose Sofitel
  and Hyatt Centric folios went; their emails carry them); stage 40 now
  errors on such a copy, and it caught the three Shashi folios too, which
  the "Your Stay at Shashi Hotel" emails carry; those loose PDFs went as
  well. 18 hotel emails filed (Sofitel invoice and folio
  to shared; Shashi and Hyatt Centric July to Elisa with that trip;
  Bakersfield, Residence Inn and Kissel Oakland August to shared) and
  paired, including the Residence Inn valet $60 and the two Kissel $31.34
  destination fees. Cold review: two older downloads of the same Expedia
  receipts in the California trip folder went too; Expedia rows carry the
  receipt's "Paid" figure (equal to the bank line) with the total, property
  fees and OneKeyCash in the note; Hyatt Centric reservations matched to
  folios by confirmation number, the Shashi Two Kings confirmation to its
  folio. Stage 40: 321 rows for 311 files, 297 pairings, 24 unpaired as
  before, 122 relevant rows without a receipt (was 140).
- 2026-10-14: Mileage, design intent only (2024 derived trips from hotel
  stays, inserted home before and after, scripted Google Maps routes with a
  headless browser for distances, classified trips by hand and summed miles
  per owner): for 2025 keep one hand-maintained trips file listing each
  trip's stops in order, stops taken from the Expedia folder by itinerary
  number (each receipt states the hotel address), distances entered from
  Maps by hand with the route link as evidence; no browser automation.

- 2026-10-14: User confirmed Sofitel Barcelona (Jul 9-11), Wynn Las Vegas
  (Aug 6-7) and Kissel Uptown Oakland (Aug 23-24) as business stays: all
  three are `biz-travel-lodging` 50/50; the two Terrace Pointe Cafe lines
  on the Wynn folios are `biz-meals` by tx_id. Unclear rows 291 -> 286.
  Reader hardening on the way: a manual CSV row with more fields than
  columns (a comma in an unquoted cell) is a one-line error.

- 2026-10-14: Mileage built. `10-sources/tools/draft_trips.py` drafted
  `10-sources/shared/manual-trips.csv` (14 trips, 51 legs, 11,578 miles,
  11,212 of them dated 2025)
  from the Expedia receipts plus `manual-stays.csv` (Shashi and Hyatt
  Centric July, Crazy Horse campground, the direct Azure Palm night):
  consecutive stays form a trip, Home before and after, Nominatim geocoding
  with address / name / city-centre fallback recorded in `geocoded`, OSRM
  driving distance, Google Maps link per leg. Sofitel Barcelona skipped (no
  driving). Python's urllib cannot verify TLS on this machine, so the tool
  calls both services through curl. Stage 50 validates the legs (chain from
  Home to Home, whole miles, shares identical per trip), leaves out legs
  outside 2025 (the 2024-12-31 drive to Tempe), writes `mileage-by-trip.csv`
  and `mileage-by-person.csv` (miles only, TurboTax applies the 70 cents of
  Notice 2025-5; user's choice), and stays
  PROVISIONAL while any trip note starts with TODO. All 14 are TODO: the
  user confirms stops, miles and split per trip. First run at 50/50:
  5,606 miles each. Cold review 2026-10-14: stage 50 now rejects a Home leg
  that does not open or close its trip (two trips under one id), legs out
  of date order, and reports each trip's dates, stays and note from all its
  legs (miles from the 2025 legs only); the tool merges stays that geocode
  to one point without breaking the chain, reads US vs foreign from the
  receipt and stops on an unreadable address, accepts a geocoding hit only
  if it names the expected city, groups by the latest checkout so far,
  calls curl with --fail and a timeout, and writes LF.

- 2026-10-14: Stages 30, 40 and 50 keep what they print in a tracked log
  (`counterparties.log`, `classification.log`, `totals.log`), like stage
  20; stage 40's log lists every TODO rule with its predicates, class and
  note. README "Where the open items live" maps each kind of open item to
  its log or file, so a cold reader finds all of them without running
  anything. User's ask: nothing left to do should be invisible. Cold
  review: a failed run writes its ERROR line into the log; a non-zero
  transfer net keeps stage 50 PROVISIONAL; a manual CSV cell spanning
  lines is an error.

- 2026-10-14: 53 receipt photos ported (52 kept, see below). `10-sources/tools/import_receipt_photos.py`
  writes compressed copies (2000 px, q80, EXIF kept; 153 MB -> 21 MB) to
  `shared/receipts/photos/` and `photos.csv` (time taken with offset, GPS,
  device, sizes, original SHA-1). User's decision: originals are not needed,
  the copies must only be legible to a reader or an LLM, and all 53 were
  read from the copies. Every photo got a row in `manual-receipts.csv` (55
  rows: two photos carry two checks each); 49 photos pair with a bank line,
  foreign ones by the AED / EUR / TL figure in the note. Four do not: a DMV
  registration card for another registered owner (not ours), the
  Empuriabrava rental registration slip (no amount), a cropped Azure Palm
  cafe slip whose line is covered by another photo, and Kofemania Moscow
  (no card line). 25 stage 30 names added for the vendors on the photos
  (Istanbul and Barcelona taxis and restaurants, Las Vegas, Sedona,
  Scottsdale, Lake Havasu, Bakersfield, San Jose, Palm Springs, Dubai);
  the user then classified them the same day (see the next entry).
  Observations for the review: the Bluestone Lane tip
  of 02-16 never posted (card $34.32 vs slip $44.32, photographed twice);
  the Wynn cafe slips show $160.07 per check against $110.07 on the folios;
  receipts print Apple Pay device numbers (2490 = Citi 4226, 0332 = Schwab
  155, 7548 = Chase 2373). The user deleted the inbox originals the same
  day; `original_sha1` now only identifies what each copy came from.
- 2026-10-14: Photo vendors classified by the user: the trip restaurants
  (Istanbul, Catalonia, Las Vegas, Sedona, Scottsdale, Lake Havasu,
  Bakersfield, San Jose, Palm Springs, Dubai) and the local meals (Finney's
  Crafthouse, Sisterita, Palace Hotel, RH Newport Beach, Kabab City,
  Shutters, Milligram) are `biz-meals` 50/50 (Zinque moved from
  not-relevant); the four foreign taxis and Uber (all 2025 rides are the
  Dubai trip) are `biz-travel-transport` 50/50, plus five Lyft rides with
  trip receipts by tx_id; Yotel Istanbul Airport is `biz-travel-lodging`;
  First Choice Hearing Aid (was medical) and the USPS passport fees are
  personal. Cold review: the two Istanbul taxi slips had been paired to
  the wrong lines (fixed by the TL rate the other Istanbul receipts
  imply); the photographed Azure Palm cafe checks and the Bright Angel
  dinner are `biz-meals` by tx_id since the hotel rules would have made
  them lodging; the Wynn cafe rows carry their $160.07 under
  `amount differs:`; the import tool checks the whole batch before
  writing.

- 2026-10-14: Sweep to minimise the manual review. Stage 30: the last 98
  unmatched description groups named (every transaction now has a
  counterparty; buckets `Vending machines`, `Chase Account 3191`,
  `Citi transfer (unidentified)` added). Stage 40, by precedent: every
  meal on a business trip -> `biz-meals` 50/50 (47 vendors, no TODO, the
  user has decided every trip meal that way so far); local cafes and
  restaurants -> `biz-meals` 50/50 (31 vendors, offsite-session precedent:
  Bluestone Lane, Parakeet, Milligram...); groceries, ice cream, shops,
  entertainment, car service, vending, refunded orders -> `not-relevant`
  (33 incl. Delta and local parking); foreign pharmacies -> medical pharmacy
  TODO; supplements on the Schwab account -> `unclear` with the Fullscript
  question; trip-city parking and ParkMobile Berkeley -> `biz-vehicle-
  parking` 50/50 by pattern, local parking not-relevant TODO; Islamic
  Center lines with donation receipts (ICOI.NET, Irvine Masjid) ->
  `ded-donations` by pattern, the recurring debits stay unclear with a
  sharper question; Apple Developer Program -> `biz-legal-memberships` by
  tx_id; LeetCode and Pearson -> `biz-legal-advice` like Hello Interview
  (TODO); T-Mobile -> `biz-communication-phone` 25/25 like Cox (TODO);
  Turkish Airlines -> `biz-travel-transport` 50/50; Emirates and flydubai
  the same with a TODO on the family tickets; Delta (a child's ticket) ->
  not-relevant TODO. Cold review the same day: every rule Claude drafted
  carries the TODO prefix, trip meals and trip parking included (the
  trips themselves are still TODO, so the meals must not be firmer than
  the trips); the trip meals hiding under 2024 "eating out" rules were
  caught (Troya Tiburon, Seeds, Healthyish Republic, Lele Cake, plus
  Chipotle and Salt & Straw by tx_id for their trip rows); the Islamic
  Center pattern rule is worded as a channel decision (ICOI.NET and the
  Masjid app are the giving channels), not a receipt decision; Mood Up
  Gida is its own name; the Sacramento lot joined the parking bucket; the
  Kleppmann book became a professional-books draft like LeetCode. Result:
  0 unreviewed, 282 unclear rows in 59 counterparties, 146 TODO rules (20
  from 2024, 126 drafts); business $130,631 spent, Ruslan $44,728, Elisa
  $33,356, provisional, of which the Emirates draft alone puts $5,822
  per person into the totals until its share is set.

- 2026-10-15: Private money gets one class, no new kind:
  `priv-other-unrelated` (kind `not-relevant`, category Private) for the
  incoming wires from individuals (Imashev, Rubtsov, Kurmangaziyev,
  Adilbekova, Ditkun, Akhay, Mayboroda, Syzdykova, Akhayev, Nurmakhanova),
  the wire fees and Apex Energetics; the user wants these summed for a
  private-loan purpose, off the return. Stage 50 writes
  `private-by-counterparty.csv` (in, out, net per counterparty) and logs
  the totals. A kind is what the scripts act on (shares, relevance,
  verdict), so an existing kind with its own class is enough.
- 2026-10-15: Victor Babalau wires ($14,016: $2,266 May 30 from Chase,
  $9,750 Jul 2 and $2,000 Jul 16 from Citi, Spanish IBAN, plus two $35
  fees) are executive development retreats (user): `biz-other-professional-development`
  (Continuing education and training, Schedule C 27a), the existing class,
  50/50 (user confirmed; the May wire memo also reads "from Elisa Salamova
  and Ruslan Suvorov business expenses"). No invoice is filed; the class expects a
  receipt from $75, so all three wires sit in
  `relevant-without-receipt.csv` until one is.
- 2026-10-15: Loose receipts paired. Nine files in the owner folders had no
  row (Next steps 1 had deferred them; stage 40 checked only listed rows).
  Stage 40 now stops on any file under a `receipts/` or `donation-receipts/`
  folder without a row (names compared case-insensitive and NFC-normalized,
  as APFS does). User: Elisa's iPhone 16 (Apple Card 04-03 $1,137.95, net of
  a trade-in), iPhone 14 and MacBook Pro renewed (Chase 4783 04-21 $446.09
  and $982.49) and Ruslan's USB-C Ethernet adapter (Chase 4783 09-09 $21.54)
  are `biz-office` by tx_id at share 1 for the folder's owner; IKEA (Citi
  4226 05-24 $579.17) is business only for the desk and chair (next entry).
  The Urth Caffe photo (2024-12-29, imported through the photo tool as
  `photos/2024-12-29__IMG_6795.jpg` after a cold review found the loose
  original) pairs with its 2025-01-02 line; the two
  CHOC bills ($1,795.84, $771.81) are statements, not payments; Sand Canyon
  Dental $74 (10-31) was paid with Mastercard 7714, not an account in the
  data. The Apple Store $29 of 12-13 was found in Mail (ruslanvs@me.com,
  Archive): the Genius Bar fee for a display replacement on the same iPhone
  16 (repair R679452804), `biz-repairs` for Elisa by tx_id, both emails
  filed; the Apple Store vendor default is gone, every line has a tx_id
  rule. Elisa's business total $38,826 -> $41,874. Mail is searched across
  accounts with JXA (`messages.whose` on dateReceived per mailbox); the
  shell cannot read `~/Library/Mail`.
- 2026-10-15: Shares are formulas. User's ask: one deterministic, uniform
  way to compute the filed amount from the transaction, covering a plain
  percentage, a receipt-specific computation and a hard-coded figure. Every
  formula cell (`ruslan_formula` / `elisa_formula`, renamed from `_share`
  the same day at the user's ask since the name had drifted; the trips file
  keeps its `_share` fractions) is `=` + an expression over `amount` (numbers, `+ - * /`,
  parentheses; parsed with `ast`, whitelisted, evaluated in Decimal):
  `=amount*0.5`, `=(179.99+120.00+119.99)*1.0775` (IKEA desk and chair with
  tax; groceries are untaxed, so a pre-tax fraction would be off),
  `=59.99*1.0775` (Micro Center adapter), `=452.53` would be a figure as is.
  A formula without `amount` needs a tx_id rule. Stage 40 writes
  `ruslan_amount` / `elisa_amount` per row (six decimals, exact for the
  usual fractions); stage 50 sums those and rounds once per group and no
  longer interprets shares. The 384 formula cells were rewritten `x` ->
  `=amount*x` (`1` -> `=amount`) in one pass; every per-class total is
  unchanged, Elisa's by-person total moved one cent because the exact
  452.52845 now enters the once-per-group rounding. User's choice: no
  bare-fraction shorthand, one grammar, a bare number is an error. An
  `items` mechanism (receipt lines in a second manual file with
  proportional spreads) built the same day was dropped for it: the formula
  in the rule, with the note naming the receipt lines, is the trail.
- 2026-10-15: Notes for the record: `40-classification/manual-notes.csv`
  (`tx_id,receipt,note`) holds free-form notes on a transaction and/or a
  receipt file, anything worth remembering that is not a decision. Stage 40
  validates the keys and writes a `notes` column into both classified
  outputs and `receipts.csv`. User's rule the same day: the formula stays
  in the review file and a thing has one note; so a tx_id rule's note is
  copied into `notes` too (formula, result and reasoning on one row), the
  iPhone repair cross-reference moved into the iPhone's rule, and the IKEA
  receipt row was cut to a label (its article list lives in the rule note).
  `manual-notes.csv` holds the Urth Caffe year-boundary note.
- 2026-10-15: Year boundary settled: the bank record date governs (user:
  cash method, so stick with the bank record). All nine Jan 2-3 lines with
  December descriptions stay in 2025, including the two UNICEF $52.60 gifts
  of 12/31 (12:21a and 12:25a Eastern). The 2024 pipeline had taken those
  two from their receipts as manual donations dated 2024-12-30, and the
  2024 return lists $503 of gifts on Schedule CA (540) Part II line 11, but
  neither return deducted them: federal took the $29,200 standard deduction
  (no Schedule A) and California the $11,080 standard deduction against
  $603 itemized (Form 540 line 18; read from `2024/2024_TaxReturn.pdf`,
  pages 23 and 33, whose text layer is garbled, so render them). Pub 526
  (2025 edition, "When To Deduct"): a credit-card gift counts in the year
  charged, a bank-account payment "on the date your financial institution
  pays the amount", the statement date; these were debit-card payments the
  Citi statement dates 01/02/2025. User: deduct them in 2025. A first cut
  had excluded them by tx_id; reverted. Donations stay 12 rows $872.93.
  Watch for 2025: with the $40,000 SALT cap and $21.7k of medical, 2025
  may itemize where 2024 did not, so donation receipts matter this year.
- 2026-10-15: Review batch (user, case by case; business classes keep
  2024's): Bagila Orazaliyeva (in and out), Christina Yi, cash deposits,
  checks 628/629 and the DMV $45 ACH and $6.54 card fee are
  `not-relevant`; Dandelion Payments and Easyship are
  `priv-other-unrelated`; Chase Account 1123 transfers are
  `excl-transfer` (a family member's account outside the project; the net
  stays open in transfers-net); the DMV registration of 07-30 ($327) is the
  personal car's, and only its $75 vehicle license fee is deductible, as
  personal property tax on Schedule A line 5c: new class
  `ded-car-registration` (kind deduction, no formula; the $75 is in the
  rule note; superseded 2026-11-28: the rule's `deductible_formula`), and stage 50 gained `deductions-by-counterparty.csv` for the
  deduction classes that had no report (rent, this one), carrying the rows'
  notes so the deductible part is visible next to the whole amount
  (TurboTax: Cars and Other Things You Own > Car Registration Fees). A
  first cut had put it under the business class, as 2024 did with $100;
  the user corrected it. The two Citi
  "Transfer to" lines carry no destination on the statements either, but
  each matches a Citi card's PAYMENT THANK YOU: $700 on 10-03 = card 2724
  same day, $3,000 on 09-29 = card 4226 on 09-27 (the only unexplained
  $3,000 debit in those days); both `excl-card-payment` by tx_id, the
  bucket's vendor rule removed. The $40 Chase wire fee of 05-30 is the fee
  for the $2,266 Victor Babalau wire of the same day; the user then put it
  with the wire (`biz-other-professional-development` 50/50; superseded by
  the links entry below: as a `fee-of` the wire it is `biz-other-bank-fees`
  at the wire's 50/50). Medical and dental bills
  stay `ded-medical-*` (user); a scan for medical-looking rows outside
  those classes found only the two Spain-trip pharmacies (TODO dropped,
  `ded-medical-pharmacy`), First Choice Hearing Aid (personal, user
  2026-10-14) and the Schwab supplement vendors, which stay with the
  Fullscript question (inventory vs personal). Unclear rows 204 -> 146,
  TODO 146 -> 144.
- 2026-10-15: Class `biz-other-education` renamed
  `biz-other-professional-development`, TurboTax description "Professional
  development and training (seminars, retreats, courses)", Schedule C line
  27a unchanged (user: streamlined naming for executive and leadership
  development). Deductible when it maintains or improves skills used in
  the business already run (Reg. 1.162-5), not when it qualifies for a new
  trade; the evidence is the invoice or program description and who
  attended, per Schedule C. For a meeting held outside North America,
  §274(h) disallows the expenses allocable to it, the fee included,
  unless holding it there was as reasonable as within North America
  (corrected 2026-10-17 after a cold review; an earlier version of this
  entry limited it to travel costs). Earlier
  entries in this log now show the new name.
- 2026-10-15: Bank fees (user: a fee is a fee, business when tied to a
  business expense, never the expense's own class). Convention in README:
  a fee takes the kind of what it relates to but its own class (superseded
  the same day by the links entry below, which derives it from the link). The three
  outgoing wire fees for the Babalau wires ($110) are `biz-other-bank-fees`
  (new class, Schedule C 27a) at the wires' 50/50; the 22 incoming $15 fees
  on the private wires stay `priv-other-unrelated` so the private net is
  right; a standalone fee is business only on an account used for the
  business, else `not-relevant` (the two Chase fees, $8); card interest and the Citi
  balance-transfer fee stay `biz-interest-card` (share still TODO, 2h); the
  Schwab $3 ATM Fee Rebate moved from `inc-interest` to `not-relevant`
  (a reimbursement). The three Stripe ACH debits ($43) stay unclear with
  the Stripe gross-vs-net question: a negative-balance pull, refund or
  fee, only the Stripe report says.
- 2026-10-15: Links between transactions (user: a dedicated relationship
  CSV with fee-of / refund-of semantics; relations are child -> one parent,
  the only many-to-many relation, receipt <-> transaction, has its own
  table). `40-classification/manual-links.csv`
  (`tx_id,related_to,relation,note`); stage 40 validates each row (both
  ids, same account, date window per relation, a fee is money out, a
  refund is money in and at most the purchase, no tx_id rule on the
  child, no chains) and derives the child's class: fee-of -> FEE_CLASS
  with the parent's formulas when the parent is business, the parent's
  class when private / unclear / unreviewed, else not-relevant; refund-of
  -> the purchase's class and formulas. An absolute parent formula becomes
  a ratio. The three wire-fee rules are gone; the first batch was drafted
  by a scratch script from reference numbers, same-day wires, incoming
  wires and fees paired in date order (a greedy nearest-wire draft had
  crossed the June pairs; cold review), and same-vendor equal-and-opposite pairs
  (see README). Refunds offset their purchases in stage 50 by sign, as
  verified on the Expedia pair (net 0.00 per person); a refund and a
  purchase it fully refunds are left out of `relevant-without-receipt.csv`
  since nothing net is claimed. The Expedia 73275912952075 pair (Signature
  Inn Oakland, Oct 16-17, cancelled) got its document from Mail
  (ruslanvs@yahoo.com Archive, "Refund status update", filed in
  `shared/receipts/email/`, paired with both halves). Events (trip or
  retreat membership) are the next relation, by rules with a date range,
  not by this table; `pays` for transfer halves after that.
- 2026-10-15: Second review batch (user, case by case): eDreams, FenbenLab,
  Get Nektr, Ketone-IQ, Fullscript orders, Chase Account 2921, Micro
  Center (but the adapter's tx_id rule), mobile check deposits and the
  Islamic Center's monthly $320/$100 Citi debits are `not-relevant`; the
  Islamic Center's other lines are donations; EGL Ship and every Zelle
  with an individual on the Schwab account are `priv-other-unrelated` (a
  Schwab-only rule where the person also appears on another account);
  Fullscript payouts on Citi checking are Elisa's `biz-income-receipts`.
  Passenger names on every airline charge, in `manual-notes.csv` from the
  descriptions, the e-tickets and two emails found in Mail and filed
  (Emirates itinerary CZERBJ with four e-tickets, Southwest A8TZTP):
  the Emirates $11,645.12 is Diana, Sofiya, Deni and Adam only, no
  Ruslan or Elisa, so its 50/50 business draft needs correcting; Turkish
  is Ruslan and Elisa; flydubai all six; Qatar's 06-17 and 08-27 charges
  have no passenger anywhere. Unclear rows 143 -> 39.
- 2026-10-15: Flights by passenger (user): Ruslan's or Elisa's share of a
  ticket is `biz-travel-transport`, a ticket without them is
  `not-relevant`. Emirates CZERBJ ($11,645, the four children) is
  unrelated, dropping $5,822.56 per person from the business totals;
  flydubai 0RHK9W is business for Ruslan's and Elisa's per-passenger
  receipts as fractions of the AED 9,424.50 booking (`=amount*1617/9424.50`
  and `=amount*1596/9424.50`, the AED 274.50 of booking-level charges
  spread the same way); Turkish VE7E7J stays 50/50 (both of them);
  Ruslan's Spirit BKREYJ is his; Diana's and Sofiya's Spirit, Diana's
  Southwest, Sofiya's Delta and Malika Denilova's Qatar ticket are
  unrelated. Then (user): Qatar 06-17 and 08-27 were business-class
  upgrades for Shirvani and Malika, unrelated; the $11 Spirit charge of
  05-07 is the seat fee of Ruslan's BKREYJ flight, business. For it the
  links table gained a third relation, `part-of`: an add-on charge for the
  related purchase (seat or bag fee, hotel incidentals), the same way as
  the purchase, -3..30 days, same account, taking its class and formulas;
  the seat fee is `part-of` the ticket and follows it. Then (user):
  Diana's two local flights (Spirit 01-11 $138.19 SNA-OAK, Southwest
  12-13 $193.44 OAK-SNA) are Ruslan's `biz-travel-transport` at `=amount`:
  he advises her on her business and the flights are for that. Sofiya's
  Spirit and Delta flights stay unrelated. Evidence to keep for Diana's:
  what the advisory work is and why her travel is Ruslan's expense, since
  a third party's travel paid by the business needs its own business
  purpose on record.
- 2026-10-15: Stripe is Elisa's practice income (user), not Ruslan's as
  the 2024-derived rule had it, and it is filed gross, as a 1099-K would
  report it (user's choice, to avoid contradicting one). No 1099-K for
  2025 was received or found in the Stripe dashboard (user, checked
  2026-10-15); the income is reportable without one. The balance summary
  for 2025 (CSV and PDF, downloaded 2026-10-15) is in
  `10-sources/elisa/stripe/` with `manual-stripe-activity.csv`, the PDF's
  activity table transcribed (the CSV has totals only): 61 charges
  $67,871.00 gross with $3,004.56 fees, 1 refund $1,178.45, 47 standalone
  Stripe fees $378.84, an advance of $636.40 netting to zero, 48 payouts
  $63,309.15; balance zero on Jan 1 and Dec 31, so no year-boundary
  timing. The 48 payouts are the 45 deposits and the 3 ACH pull-backs on
  Citi 7055 (negative payouts covering a negative balance, $43.16), now
  `excl-processor-payout` (new class). Stage 50 files Elisa's line 1
  $67,871.00, `biz-other-refunds` $1,178.45 (27a per the CPA's 2025-09-02
  note; Schedule C line 2 would be the textbook line, same tax) and
  `biz-other-processor-fees` $3,383.40, net $63,309.15 = the bank, and stops
  unless the transcription adds up to the downloaded CSV and the payouts
  match the bank lines in count and amount. `business-income-by-
  counterparty.csv` added: Elisa $68,668.08 with Fullscript ($797.08, bank
  lines as received), Ruslan $0. The dashboard screenshot was deleted,
  the report covers it. Open: what the $636.40 advance was (Stripe
  Capital would be a loan, not income; it nets to zero in 2025).
- 2026-10-15: A deny on `Edit(~/Library/CloudStorage/Box-Box/**)` in
  `~/.claude/settings.json` blocked every edit here; the user removed it (an
  allow or `!` carve-out cannot override a `~/`-anchored deny).
- 2026-10-15: Sign audit: no sign errors. Every running balance agrees with
  the signed amounts (Chase checking 1079, Schwab 362, Chase savings 24,
  Capital One 1, Citi statement fills 57 + 5), card and loan payment halves
  carry opposite signs, refunds reduce spend, income is negated back in
  stage 50. Hardening from it: stage 20 now checks each running balance
  and rejects raw signs a format does not use (Chase card and Apple Card by
  type, Citi Debit/Credit, Schwab, Capital One, Tower, whose loan export
  signs a payment negative); the statement tool's overlap comparison reads
  Debit as out and Credit as in whatever sign the layout prints. Loans,
  user's decisions the same day: Tower 63959 is the Bill Consolidation
  personal loan ($508.53 a month), Tower 00210 the 2018 Honda Odyssey car
  loan ($391.54, account not in the data); car loan payments and interest
  are not deducted. SST is a personal loan, not a car loan (user, same
  day); its interest is excluded only because its statements are missing. `excl-loan-principal` (which held
  whole payments) became `excl-loan-payment`, both halves of a payment to a
  loan account in the data; the loan accounts' own rows had been
  `excl-transfer` and the Apple Card $29 of 12-15 sat in `excl-transfer` on
  one side and `excl-card-payment` on the other, which was the whole
  -14,443.52 of next step 7. Payments on loans outside the data are
  `not-relevant` (SST by counterparty, the 12 Honda payments by tx_id since
  both Tower loans share one description). `biz-vehicle-interest` is gone (no rule used it).
  Interest was counted nowhere: it is now filed by stage 50 from
  `10-sources/shared/manual-loan-interest.csv`, the lenders' annual figures
  with the statement as evidence (Tower $1,556.55, Citi $3,458.37 as
  `biz-interest-loan`, drafted Ruslan's at `=amount` with TODO; the Honda
  $310.18 and SST, interest not on file, listed as `not-relevant`). Stage 50 nets
  `excl-card-payment` and `excl-loan-payment` like transfers, per class.
  Result: loan payments net to zero, transfers to +3,499.00 (Chase Account
  1123 alone), card payments to +4,496.18 (Synchrony $1,029.24, a card not
  in the data, and a Chase card gap of $3,466.94); Ruslan's business total
  +5,014.92 provisional.
- 2026-10-15: `priv-other-unrelated` dropped in favour of `not-relevant`
  (user: not ready to decide how private money should be told apart). Its
  32 rules now say `not-relevant` with their notes kept ("private money
  with an individual", the Schwab Zelle rule notes), so the distinction can
  be rebuilt from the notes if it is wanted again; three Schwab-scoped
  rules that only repeated their counterparty's `not-relevant` default
  went (Korableva, Uzilevskiy, Shishkin; Korneeva's stays, her default is
  `unclear`). Stage 50 no longer writes `private-by-counterparty.csv`; a
  fee of a private transaction is `not-relevant` like any other fee of a
  non-business line. The earlier entries above name the class as it was.
- 2026-10-15: Every line left `unclear` is irrelevant (user): the 15
  `unclear` rules (28 rows) are `not-relevant`, each note keeping its open
  question after "the open question was:", so a line can be reopened by
  its note. Korneeva's Schwab-scoped rule went, since it now repeated her
  default. Stage 40: 0 unreviewed, 0 unclear; no total moved (unclear rows
  fed nothing). The `unclear` class stays as the marker for future lines.
- 2026-10-15: One-off offsite meals dropped (user): a `biz-meals`
  counterparty with at most 2 lines under $25 in total is `not-relevant`.
  40 counterparties, 44 lines, $493.99 (coffee shops, bakeries, ice cream;
  Enjoy it Empuriabrava has a receipt but falls under the floor too); each
  rule note says so and keeps the old note after "was biz-meals:". 38 of
  them were sweep drafts, so the TODO notes fell 140 -> 102. Business:
  Ruslan 49,035.27 -> 48,788.28, Elisa 39,784.90 -> 39,537.90. A new
  counterparty that would fall under the floor should get the same rule.
- 2026-10-15: Apple app proceeds are Ruslan's business income (user):
  Apple paid $2.38 by ACH on 2025-09-04 to the customer ContactBook Inc.
  (CitiBusiness checking 207086182, not our account), who handed it over.
  The customer's September statement is the evidence, filed as
  `10-sources/ruslan/income/2025-09__ContactBook-Citi-statement__Apple-ACH-2.38.pdf`;
  the money is the first row of `10-sources/ruslan/manual-transactions.csv`,
  dated the last day of the month of receipt (user's convention for money
  handed over), counterparty `Apple (app proceeds)`, `biz-income-receipts`
  at `=amount` for Ruslan. No Apple deposit is in our own accounts.
- 2026-10-15: Consistency check against 2024 (2024's description rules
  replayed on the 2025 lines, plus its manual and interest rows). Same
  treatment and split wherever both years have the vendor (rent and
  utilities 0.1261/0.0766, Cox 25/25, renter's insurance, hotels and
  offsite meals 50/50, cloud, software, Hello Interview, TurboTax,
  incorporation, Delaware, card interest Ruslan's). Fixed: Box's $15 plan
  is personal again (12 tx_id rules), the $45 plan business, $540 as in
  2024. Differences that are the user's 2025 decisions: Zaytoon, Eureka!,
  Lyft, Sisterita, Salt & Straw as business; Elisa's devices, IKEA, the
  Micro Center adapter; Namecheap for Elisa; one-off cafes dropped; Apex
  unrelated; the DMV fee on Schedule A instead of $100 business; car loan
  interest not deducted (2024 deducted the Honda's at 50.08% business
  use). Open (next step 2l): T-Mobile, 2024 claimed a flat $40 x 12 = $480
  per person as a manual expense, the 2025 draft is 25/25 of the bills
  ($616.52 each); SST, 2024 deducted $470.89 of its interest (the rest
  allocated to the ASPIRE / Coding Dojo cost, in Calc 2024.numbers), from
  portal print-outs; 2024's personal loan interest ($6,796.50, all
  Ruslan's) also had Discover and two SoFi loans, which have no 2025
  payments in the data. 2024's PayByPhone rule (SF MTA meters, Elisa's,
  "visiting Aika") was specific to 2024 and is not carried over.
- 2026-10-15: Class categories and subcategories (what goes into TurboTax)
  renamed to 2024's names wherever 2024 had the item: "Loan interest" /
  "Credit card interest" and "Personal loan interest" (were "Interest paid"
  / "..., business use"), "Home" / "Rent", "Renter's Insurance",
  "Utilities" (were "Home office" / "..., home office share"), "Cell phone
  service", "Internet service", "Website", "Mileage", "Parking fees for
  work", "Incorporating services", "Internet Cloud Infrastructure and
  Resources", "Other taxes and licenses expenses"; ", business share"
  dropped from "Bank and account fees" and the registration class. Kept on
  purpose: "Professional development and training (...)" (user's rename),
  the generic office equipment, travel transport and small purchases
  names (2024 had no general counterpart). The split lives in the
  formulas, not the name. Class keys unchanged, so no rule changed.
- 2026-10-15: T-Mobile at 2024's flat rate: $40 per person per month on
  each of the 12 monthly bills (tx_id rules, `=40` each), $480 each for
  the year; the vendor default is `not-relevant` (the $10 of 06-16 and
  anything else). The bills rose from 2024's $160 a month to $172 in
  January, about $200 from April and $230 from July; the bill emails show
  only the balance, and the user confirmed there was no plan change, so
  the rate is not scaled. Replaces the 25/25 draft ($616.52 each).
- 2026-10-15: Line items reviewed under the renamed classes. Two new
  classes: `biz-advertising-marketing` (Advertising / Online marketing and
  SEO services, line 8) for Armil F. Velos's SEO work ($500, Ruslan), and
  `biz-insurance` (Insurance / Device protection plans, line 15) for
  AppleCare+ on Elisa's business iPhone 16 Pro Max ($13.99 a month from
  04-03, 9 charges, $125.91, Elisa's; it had been Ruslan's cloud). Apple
  (services) split by the receipts: iCloud+ 6 TB ($29.99 a month) is
  Ruslan's data storage; Norka VPN with a Russian IP on Elisa's account
  ($9.99 in Jan and Feb) is personal; $7.99 (05-02), $11.99 and $18.99
  (12-29, 12-30) have no receipt and stay Ruslan's cloud as TODO. The rest
  fit their names: parking lines are meters and garages, card interest is
  interest plus Citi's balance-transfer fee (a finance charge, as in 2024)
  and two $0 membership fees, utilities and taxes as named.
- 2026-10-15: Mileage audit against the transactions. The May 7-8
  "Sunnyvale" trip was flown (Ruslan's Spirit BKREYJ SNA-OAK round trip,
  no road fuel, Lyft both days; user: flown, Ruslan alone): its 787 driving
  miles are gone and the Cherry Orchard Inn stay (Expedia 73100386156485
  by tx_id, the inn's deposit and refund by counterparty) is Ruslan's at
  `=amount`. The July trip did not end on 07-22: the receipts place it in
  San Francisco and Tiburon on 07-22, Sacramento and Elk Grove on 07-23,
  Fresno on 07-24 (nights stayed privately), so the last leg became six
  legs, 567 miles instead of 396 (user approved). The New Year return ran
  via Phoenix and I-10 (fuel at Tonopah and Quartzsite): Flagstaff -> Pilot
  Tonopah -> Home, 493 instead of 466. New legs geocoded with Nominatim
  and routed with OSRM like the draft; Elk Grove and Fresno only to the
  city. 2024 claimed only the trip's Home -> Tempe leg (364 miles), so no
  mile is counted in both years. Total 11,212 -> 10,623 miles. Seen, not
  changed: FasTrak reloads ($30-55, year-round, so Orange County toll roads
  too) stay personal like 2024's tolls unless the FasTrak statement ties
  tolls to trips; the May trip's Lyft rides ($163 on 05-07 and 05-08) are
  not claimed; the Oz Korean BBQ Elk Grove dinner ($457.98, 8 adults and 3
  children) is a business meal by the trip-meal rule.
- 2026-10-15: Mileage follow-ups (user): the Oz Korean BBQ Elk Grove
  dinner is a business meal (TODO dropped); the May trip's four Lyft rides
  of 05-07 and 05-08 ($162.58) are Ruslan's business travel by tx_id (the
  $108.59 ride is over $75 and needs its Lyft receipt); FasTrak reloads
  ($565) are business at the car's business-use share, 10,623 of 17,510
  miles, split 50/50 like the miles ($171.39 each), under
  `biz-vehicle-parking`, whose subcategory became "Parking fees and tolls
  for work" (2024's "Parking fees for work" did not name tolls).
- 2026-10-15: Local drives to offsite sessions added (user's ask): the
  home office is the principal place of business, so home -> session ->
  home is business mileage. `10-sources/tools/draft_local_trips.py` drafts
  `10-sources/shared/manual-local-trips.csv` from the `biz-meals` lines in
  Orange County plus the receipted Shutters lunch in Santa Monica (08-27)
  and `10-sources/shared/manual-venues.csv` (addresses from web listings,
  OpenStreetMap and the user's Google Maps link for Bluestone Lane Old
  Towne Orange; venues known only to the city are routed to the centre and
  marked `city`). One trip per visit day (receipt date, else the card's
  MM/DD, else the bank date), Home -> venues in bank order -> Home, 50/50.
  219 days, 2,395 miles; Redshift Lake Forest is a 7-mile round trip on 177
  of them. Stage 50 reads both trip files. Business miles 10,623 -> 13,018
  (6,509 each, no half mile now); the FasTrak business share moved to
  13,018/17,510 ($210.03 each). User the same day: the distances look
  right, so a local trip is confirmed unless a venue behind one of its
  charges is still TODO; every Redshift charge (labelled Lake Forest,
  Laguna Hills or Irvine, and the online orders) is the one Lake Forest
  shop. 4 local trips remain TODO (Blue Hummingbird Irvine).
- 2026-10-15: Apple (services): the $29.99 iCloud+ charges are Ruslan's
  data storage ($359.88) and AppleCare+ for Elisa's iPhone ($13.99 x 9,
  $125.91) stays her `biz-insurance` (user, after briefly making it not
  related); the Norka VPN and the three subscriptions without a receipt
  ($7.99, $11.99, $18.99) are not related (user). This supersedes the
  unknown-subscription part of the renamed-classes entry above.
- 2026-10-15: Stage 50 writes `turbotax-expenses-ruslan.csv` and
  `turbotax-expenses-elisa.csv` for TurboTax's "Add your expenses as-is"
  upload (one spreadsheet or one summary; TurboTax documents no format, so
  a summary by category): one row per class, the person's amount, meals at
  the full amount; home office (Form 8829) and mileage (miles) are left
  out because TurboTax asks for them in their own sections. Ruslan
  $40,670.42 + home office $8,032.86, Elisa $34,789.70 + $4,889.58,
  within a cent of `business-by-person.csv` (each class rounded on its
  own; stage 50 warns beyond rounding). Provisional like the rest until the TODOs
  are settled.
- 2026-10-15: Stage 50 writes `turbotax-home-expenses.csv` for TurboTax's
  "Enter expenses for your entire home" screen: rent $61,300.00 (12
  months at $4,900 plus a $2,500 half of January 2026 paid on 12-31,
  deductible when paid under the 12-month rule), insurance $158.00,
  utilities $2,339.27 (CA Submeters, SCE, SoCalGas, Waste Management),
  casualty, repairs and other 0. TurboTax applies each person's share.
- 2026-10-17: Cold review of the TurboTax summary files. Home office
  shares now the filed 2024 fractions (`=amount*276/2192`,
  `=amount*168/2192`): Ruslan 8,044.83 -> 8,032.86, Elisa 4,886.87 ->
  4,889.58. Stage 50: the home office classes are the ones named in
  HOME_FIELDS, checked against each class's form in both directions;
  `biz-vehicle-mileage` is never an upload line; a net-negative class in
  an upload file stops the run; upload + home office is checked against
  the business total within rounding.
- 2026-10-17: Home office: the usual computation stays (user, after trying
  whole amounts without shares): the home office rules carry each
  person's share as the filed 2024 areas, `=amount*276/2192` (Ruslan) and
  `=amount*168/2192` (Elisa), and those areas are facts in the new
  `10-sources/shared/manual-home-office.csv` (2,192 sq ft home, same as
  2024). Stage 50 checks every home office line against that file and
  logs the areas; the TurboTax report `turbotax-home-expenses.csv` holds
  the whole-home amounts for the "entire home" screen, and the upload
  files leave the home office out. Home cleaning is home office "Other
  expenses" (not repairs: Pub 587 repairs keep the home in working order;
  same Form 8829 result either way): new class `biz-home-other`, David
  Ashur Carpet Cleaning $300.00 on 06-17 (user); cleaning of an office
  alone would be a direct expense instead. Business totals: Ruslan
  $48,741.06, Elisa $39,702.26.
- 2026-10-17: Stage 60 `60-turbotax/` (user): everything TurboTax-specific
  moved out of stage 50. `turbotax.py` reads the stage 50 reports and
  writes `expenses-ruslan.csv`, `expenses-elisa.csv` and
  `home-expenses.csv`; it stops unless upload + home office matches
  `business-by-person.csv` within rounding, and its log ends with stage
  50's verdict. An entry sheet of the hand-typed figures was built and
  dropped the same day (user: every figure already lives somewhere):
  income stays in `business-income-by-counterparty.csv`, the 2024 home
  office carryovers are not kept (TurboTax brings them forward from the
  2024 return; user), and the
  vehicle figures of Schedule C Part IV (odometer 89,868 -> 107,378 in the
  new `10-sources/shared/manual-vehicle.csv`, commuting 0, total 17,510,
  other = total - own business - commuting) are columns of stage 50's
  `mileage-by-person.csv`, which also checks that the total holds both
  people's business miles. The `50-totals/turbotax-*.csv` files
  of the entries above are gone; stage 50 keeps only the check of the
  home office lines against the areas.
- 2026-10-17: Odometer start corrected from the photo's EXIF GPS (cold
  review): taken 61 road miles past the Flagstaff hotel, so the year began
  at 89,807, not 89,868; total 17,510 -> 17,571, other miles 11,001 ->
  11,062 per person, FasTrak business share 13,018/17,571 ($209.30 each).
  The photo is a compressed copy in `10-sources/shared/vehicle/` (user:
  compress).
- 2026-10-17: Cold review of the 22 commits since 2026-10-15 (no figure
  wrong; outputs reproduce from HEAD). Stage 50 now stops if a meal a
  local drive lists is no longer a `biz-meals` line of that counterparty
  and amount within 10 days after the visit (the drives are drafted from
  stage 40 output), if either trip file is missing, and treats a
  lower-case "todo" trip note as TODO too.
- 2026-10-18: Card lines are dated in the local-drives draft: card exports
  give the transaction date (on the Citi card statements, every line whose
  Sale and Post dates differ sits in the export on its Sale date; Chase
  and Apple export a Transaction Date), so `draft_local_trips.py` no
  longer applies the three-day posting-lag skip to them; it had dropped
  real Orange County visits right after trips. A first fix the same day
  read the Sale date from the Citi PDF statements, assuming the export
  carried the Post date; a cold review showed the export already is the
  Sale date and that fix only half worked, so it was replaced by this
  rule. zpizza is personal (user). Local drives 219 -> 232 days, 2,395 ->
  2,486 miles; business miles 13,018 -> 13,109 (6,554.5 each, rounded
  down to 6,554 for Part IV); FasTrak share 13,109/17,571 ($210.76 each).
  Business totals: Ruslan $48,721.72, Elisa $39,682.93. Cold review the
  same day: the export's date is the card's Sale date, the settlement
  day, which for a tipped sit-down meal is often a day after the meal
  (receipts fix those); every line the change admitted is a same-day
  card-reader payment (Redshift). Stage 50's meal check now accepts a
  bank line from 3 days before the visit (a receipt dated after its bank
  line); zpizza's venue row went.
- 2026-10-18: Review of the 24 commits since 2026-10-15 (two findings, no
  current figure affected): a local drive now lists each meal's tx_id
  (then as text, `meals: <counterparty> <amount> tx <tx_id>`; since the
  next entry as the `tx_ids` column), and stage 50 checks that
  exact transaction is still a `biz-meals` line of that counterparty and
  amount, backing one drive (matching by counterparty and amount in a date
  window let another same-priced Redshift line keep a reclassified meal's
  drive); a linked child keeps its parent's formula only when it is
  proportional to amount (f(0) = 0, f(2a) = 2 f(a)), otherwise it gets the
  parent's computed ratio (`=amount-20` on $100 would have given a $50
  refund $30 instead of $40). Outputs unchanged but for the tx ids.
- 2026-10-18: Relationships live as key columns in the file whose row owns
  them, never inside text (a three-model consultation, Fable's proposal
  adopted; a generic relationship table and a separate drive-meal table
  were rejected). Both trip files: `stays` renamed `evidence` (words for
  the reader: hotel receipts, or a local drive's meal labels) and a new
  `tx_ids` column on a trip's first leg (space-separated, blank on the
  out-of-town trips so far). Stage 50 checks every id exists and backs one
  trip; a local drive must name at least one meal (an empty list used to
  pass), each still a `biz-meals` line paid out, and its `evidence` must
  equal the labels rebuilt from the ids. `mileage-by-trip.csv` shows
  `evidence`. Links: one row per child (child -> one parent, as decided;
  stage 40 had accepted several agreeing parents). A relation that needs
  attributes of its own gets its own table, as receipts have. Later, when
  needed: lodging charges in the out-of-town trips' `tx_ids`, a `tx_id`
  column in `manual-stays.csv`, transfer halves as a `pays` link.

- 2026-10-18: Open questions resolved by a ladder before they reach the
  user (two three-model consultations; Fable's design with Codex's
  refinements). Provenance is a field: `manual-venues.csv` gained `basis`
  (user / map / web / document / bank), `lat`, `lon`, `checked` and
  `question` (`<kind>: <text>`); no confidence column.
  `10-sources/tools/resolve/questions.py` derives what is open from those
  fields (kinds venue-address, venue-evidence, chain-branch), shared by
  stage 50 and the resolver. `resolve.py` runs the OpenStreetMap step and
  checks every model proposal in code before writing a venue row (page
  fetched, quote with street number and the venue's name word on it, the
  address geocoded to a door by the Census geocoder or Nominatim with a
  house number or an OSM object at a receipt photo's GPS, every receipt
  photo within 150 m); `recipes.csv` is the ladder, `prompts/` the model
  prompts, `attempts.csv` every attempt; the `resolve-questions` skill runs
  it. First run on the 25 open venues: OSM settled 10, Sonnet web search 7,
  Fable escalation 3 (Seabutter, Fonda Modena, Pieology) and the photo
  fallback placed Parakeet's door; 4 left for the user (both Blue
  Hummingbirds, Par Fogo, Center Cut Grill). Findings on the way: Finney's,
  Fonda Modena and Spa Food House had been routed to the city centre; the
  Census geocoder was the missing tool (Nominatim falls back to a road's
  midpoint without a house number). `draft_local_trips.py` takes its TODO
  from the venue questions and no longer stamps "confirmed by the user":
  local TODO trips 4 -> 7, which the stamp had hidden. The drafter also
  re-geocoded each venue's address instead of using its checked door (the
  same road-midpoint error); it now uses `lat`/`lon` when present. User's
  answers the same day: Blue Hummingbird Irvine is the Coffee Roastery,
  13844 Alton Pkwy, for every visit (the user's Google Maps link); PAR*FOGO
  is Fogo de Chao, 623 Spectrum Center Dr (PAR* is the POS prefix); Center
  Cut Grill (a mobile caterer) is `not-relevant`; Blue Hummingbird Rancho
  Mission Viejo is Canyon Coffee, 75 Esencia Dr (the user's Maps link;
  `resolve.py answer` now takes a Maps link and stores its pin, for doors
  the geocoders cannot place). No venue question is left. Local drives
  2,486 -> 2,405 miles (the Irvine visits are 2-8 mile round trips, not
  16-21 to the city centre), business miles 13,109 -> 13,028 (6,514 each
  on Part IV), FasTrak share 13,028/17,571. Stage 50 writes
  `open-questions.csv` (venues, TODO trips and loans, stage 40's TODO
  rules; 111 today). Business totals: Ruslan $48,691.81, Elisa
  $39,653.02.
- 2026-10-18: Cold review of the resolver (staged). Little Arabia had been
  accepted at 638 N Brookhurst from a web listing while its paired receipt
  (`IMG_8227.jpeg`) prints 660 S Brookhurst: now basis `document`, the
  receipt as evidence (a receipt that prints the address beats the web).
  Sajj had been accepted from a single OpenStreetMap hit although its row
  said "one of several Irvine Sajj": reopened as a chain-branch question;
  OSM now only confirms a recorded address. The checks were too weak: the
  name test now needs the counterparty's name as a phrase on the page (a
  first word passed "Little", "Dandelion"), the quote the street number and
  street name, a city an exact match (not a substring of "Orange County"),
  every receipt photo within 150 m (was any); the eliminate identifier
  must occur in the card descriptors, not the city. Under them Sana's,
  Dandelion, Fonda Modena and Spa Food House reopened with their
  candidates as the question. A settled venue needs `lat`/`lon` (Redshift,
  behind 194 drives, had none; its door was geocoded, no drive changed);
  `document` and `map` bases are checked. `resolve.py check` is now
  `apply`; `answer` is keyed by venue and logs its evidence; attempts log
  the recipe's prompt. Stage 50 stays PROVISIONAL while a venue question
  is open and stops if a local drive is stale against the venues. Local
  drives 2,406 miles, business miles 13,029 (6,514 each on Part IV),
  FasTrak 13,029/17,571; business totals Ruslan $48,691.83, Elisa
  $39,653.03; 5 venue questions, 7 local drives TODO. User's answers the
  same day: Little Arabia, Dandelion Cafe (4106 Newport Pl) and Sana'a
  Cafe (22621 Lake Forest Dr) by Google Maps links, whose pins are now the
  doors (Little Arabia's pin is about 70 m from the receipt's 660 S
  Brookhurst; `answer` now also confirms a settled venue); Sajj, Fonda
  Moderna and Spa Food House are personal (`not-relevant`, venue rows
  gone). No venue question is left. Local drives 231 days, 2,375 miles;
  business miles 12,998 (6,499 each on Part IV); FasTrak 12,998/17,571;
  business totals Ruslan $48,600.67, Elisa $39,561.88.
- 2026-10-18: Second cold review of the resolver (figures all consistent;
  no venue was open, so nothing moved). Hardening for future runs:
  `apply` holds a venue with a paired receipt but no photo GPS as
  `candidates` until the receipt is read (the Little Arabia case is now
  code, not only an instruction); a proposal's method and model must be
  the recipe's for its step (a chain branch can no longer be accepted by
  a web-search proposal); the eliminate identifier must be more than the
  venue's name, the city or a payment prefix and appear on the surviving
  branch's page; the quote needs the street number followed by the street
  name ("1" in "Suite 1" no longer passes); the Nominatim door must carry
  the queried house number; the OSM step matches the whole name and an
  exact city, and confirms only a row already at address precision; each
  accept is written before its attempt is logged; `answer` refuses a Maps
  pin more than 300 m from the geocoded address; `questions.py` checks
  precision and that `lat`/`lon` are numbers in California. Stage 50 also
  stops on a drive left TODO after its venues settled. Home is still
  geocoded to the street Baluster (Nominatim has no house number): the
  Census door is 464 m away and would add 273 miles (1-3 per leg), so it
  stays as the user confirmed the distances on 2026-10-15 until a Maps pin
  of the house sets `HOME_AT` in `draft_local_trips.py`. Open questions:
  108 (93 rule drafts, 13 trips, 2 loans, no venue). Not changed, for the
  user to decide: `resolve.py` and `draft_local_trips.py` are repeatable
  tools that rewrite files in `10-sources` (the agreement names one-time
  tools), and `attempts.csv` is a log kept there.

- 2026-10-18: Whole-project review (outputs reproduce from HEAD; no sign
  or formula error found by three independent reads). Fixed: stage 20
  writes its ERROR line into its log on failure like the other stages;
  stage 30 rejects ragged and multi-line rule rows and keys its
  stale-pattern check on pattern and account; `draft_local_trips.py` keeps
  a meal when a venue recurs non-consecutively in one day (it had dropped
  it from `tx_ids` silently; no 2025 day has that pattern), knows the
  remaining Orange County cities (Brea, Buena Park, Cypress, Westminster,
  Seal Beach, Stanton, Placentia, La Habra, Los Alamitos, La Palma, Villa
  Park, Rancho Santa Margarita, Midway City: a meal there without a venue
  row now stops the tool instead of passing as a trip meal) and says it is
  repeatable; not rerun (network; the code fixes change none of today's
  rows, as a re-derivation without routing confirmed). The 2024-derived
  Grand Canyon and Havasu Adventure lodging rules covered no lodging:
  gift shops, the general store, the park entrance and the jet-ski
  outfitter ($792.20 at 50/50 under Hotels) are drafted `not-relevant`
  and the Maswik cafe a trip meal by tx_id (all TODO, as the user's Next
  step 6 asked). The AWS and Auth0 notes lost an Apple comment copied by
  mistake. The `10-sources` agreement now names the repeatable tools that
  write there; README states stage 50's full FINAL conditions; the skill
  says what a "skip" answer means; Next steps corrected (T-Mobile,
  Eureka!/Parakeet, 53 photos, 94 TODO rules, the 13 trips, Chase 6768).
  Found and left for the user: the Chase United Explorer card 6768 is an
  account outside the 2025 data (step 7), the HSA distributions of
  $8,395.51 (step 8), and step 10. Business totals: Ruslan 48,600.67 ->
  48,216.73, Elisa 39,561.88 -> 39,177.94.

- 2026-10-19: Open items differentiated by severity (user: an inconsistency
  between recorded facts must be addressed, a draft only confirmed; one
  list, nothing hand-ranked). `open-questions.csv` now carries `severity`
  (1 inconsistency, 2 missing data, 3 draft or decision) and `at_stake`
  (business amounts, interest, miles at 70 cents), sorted top-down.
  Severity 1 is found in code from keys: the new
  `10-sources/shared/manual-away.csv` (who was away when, flown trips
  included: Ruslan May 7-8, both Jun 30 - Jul 11 and Dec 18-31, each with
  the ticket or booking that dates it) against the local drives (a share
  for someone away) and the meals (split between both on a day exactly one
  was away: a joint session is impossible wherever it was, so Peet's
  Oakland is caught as well as Redshift); offsite-session parking on a day
  no drive, trip or absence covers; the same receipt document twice with
  the same item label on one transaction (two documents of different kinds
  about one payment stay legitimate). Severity 2: a paired class that does
  not net to zero, and `50-totals/manual-open-items.csv`
  (`key,kind,at_stake,question,note`) for items no input row owns, nine
  rows today. The drafter reads the away file (nobody home: no drive; one
  away or meals that disagree: a TODO note), and a drive's shares now
  follow its meals (0.5/0.5 or 1; every current drive is unchanged); its
  `visit_date` moved to `resolve/questions.py` with `load_away` and
  `session_people`, so stage 50 and the drafter share one definition, and
  stage 50's drive check expects the TODO exactly when a venue is open, a
  person was away or the meals disagree, and checks the shares. The two
  May drives were hand-marked with the note the drafter now writes (not
  rerun: network). Four rules reopened with TODO (TurboTax, FreeTaxUSA,
  Costco membership, the Bright Angel dinner). Open questions: 139
  (inconsistency 13, missing-data 6, decision 5, loan 2, rule-draft 98,
  trip 15; the counts and part of the design are superseded by the two
  entries below, the same day and 2026-10-21). No total moved.

- 2026-10-19: Three-model review of the staged set (Claude, Codex, Gemini;
  user: the away calendar must not narrow what counts as an
  inconsistency). Fixed: whereabouts are one fact built from
  `manual-away.csv` (now with `where`; people together write the same
  text) and the driven trips of `manual-trips.csv`, read two ways in stage
  50, certainly away (absences, a trip's interior days) against drives
  from home and local-venue meals, and travelling (every day a trip or
  absence touches) that a meal away from the local venues must fall on and
  that excuses trip parking; so a local meal in the middle of a driven
  trip, a trip meal with no trip, a meal at a local venue while everyone
  was away, and two people on different trips are all caught, not only
  the one-away case. Parking is checked on the exact day and by place (a
  local drive that day to a venue in the city the meter names): 13 meter
  lines surface, six with no session that day and seven parked in Laguna
  or Newport Beach while the drive went to Lake Forest. Smaller: a "0"
  share is not participation; a Feb 29 description date no longer raises;
  stage 30 and 40 readers reject a row with too few fields; the receipt
  duplicate key keeps the extension; a drive whose meals disagree must be
  0.5/0.5; severity 2 is printed in the log; `tx_ids` are validated before
  the drive checks; stage 50 judges a drive's venue questions over every
  charge's venue as the drafter does. `manual-open-items.csv` kinds are
  `missing-data` and `decision` only (an inconsistency is found, never
  typed); its three keyed rows became TODO notes on the Oz Korean BBQ,
  Cafe de Palma, Uber and Citi interest rules. Open questions 152:
  inconsistency 26, missing-data 6, decision 2, loan 2, rule-draft 101,
  trip 15. Not done, needs the user: `tx_ids` on the out-of-town trips and
  a `tx_id` in `manual-stays.csv`, so lodging and transport (charged before
  the travel) can be checked against trips by key; and the receipt photos'
  GPS and time (`photos.csv`) as a further whereabouts fact.
- 2026-10-21: Three-model review of commit 6f750dd (Claude, Codex, Gemini).
  Two defects: the two May drive notes had been hand-edited with an
  unquoted comma, so the rows had 13 fields and stage 50, reading the trip
  files with a plain reader, silently truncated them (both trip files are
  now read with stage 40's strict reader); and an absence's first and last
  days counted as certainly away while a driven trip's did not, so the May
  7-8 Redshift sessions were listed as impossible although the Spirit
  ticket has Ruslan leaving SNA at 3:16 PM on 05-07 and landing back at
  3:32 PM on 05-08. Whereabouts are now one definition in
  `resolve/questions.py` for stage 50 and the drafter (`absences`,
  `whereabouts`, `conflicts`): dates are the granularity, a span's boundary
  days are travelling, its interior days certainly away, and a person
  certainly away by one record and recorded elsewhere that day is an
  inconsistency (none today). A local-venue meal on the day someone flew
  out or back is a `travel-day` question (severity 3, 3 today: the May
  Redshift lines), not nothing and not a contradiction; a driven trip's
  boundary days need none (the meal was on the way; the car's days get no
  local drive, the rationale the drafter's trip-day skip lacked). The
  session day and its drive are one definition too (`session_meals`,
  `session`): stage 50 rebuilds every session day from the meals in bank
  order (`classified-transactions-by-date.csv`) and requires the drives to
  be exactly what the drafter would write (one per session day, none
  elsewhere, same stops, meals, shares, note), so a newly eligible meal
  without a drive or a changed venue address stops the run. Parking: a
  drive counts for a meter only when the people the meter is filed for all
  have a share in it, stops are matched to venues by their whole label, and
  the city of an address is the part before the two-letter state (a
  city-only address no longer yields "CA"). Rule-draft stakes match rows
  with stage 40's own `pick_rule` instead of the shortened `class_rule`
  text (every stake unchanged). The two `decision` rows of
  `manual-open-items.csv` lost their typed figures (they had already
  drifted). The drafter was rerun (network available): 231 days, 2,375
  miles, only the two May notes changed. Docs: step 1 says 122 rows, step
  10 no longer lists the family meals and Citi interest as manual rows,
  README states the `decision` rows' severity once. Open questions 150:
  inconsistency 21, missing-data 6, decision 2, loan 2, rule-draft 101,
  travel-day 3, trip 15. No total moved. Not done, the user's call: whether
  a `decision` row should block FINAL as a missing account does.

- 2026-11-27: Absences are a first-class thing (user). The calendar of who
  was away when moved out of `resolve/questions.py` into
  `10-sources/tools/resolve/whereabouts.py`: an `Absence` record (person,
  dates, place, whether the car was away, source file, trip id) and one
  `Whereabouts` object (`away`, `travel`, `without_car`, `car_away`, `lag`,
  `conflicts`) built by one `load` from `manual-away.csv` and the driven
  trips, used by the drafter and stage 50 alike; the two separate builders,
  the five values passed around and the test of a place text starting with
  `trip ` are gone. Data unchanged: the away file keeps the absences the
  car stayed home for, driven trips are read from the trips file, no date
  typed twice (the alternative, every absence as a row of the away file,
  was not taken). Stage 50 writes the calendar as `whereabouts.csv` (31
  rows). The rules are unchanged but two: an away-file place that
  happened to start with `trip ` is no longer taken for a driven trip, and
  a trip leg without a trip id now stops stage 50 (it had been counted as
  a trip named "").
  Every other output is byte-identical but the "Wrote" line of
  `totals.log`, which names the new file; the drafter was not rerun (stage
  50's check that the drives are what it would write passes, and a run
  with the network stubbed wrote the same file). The drafter also reports
  a trip date or share that does not parse as a one-line error naming the
  trip, where it used to end in a traceback.

- 2026-11-28: Whole-project cold review for contradictions (every stage
  reruns clean from HEAD; no arithmetic, sign or formula error). Two
  recorded facts contradicted a rule's reason. The Dubai TODOs of
  2026-10-18 asked about the four children's part of the Uber rides and
  the Cafe de Palma meals, but the children left LAX on Dec 25 (Emirates
  CZERBJ) and the rides and meals are Dec 23 to the morning of Dec 26:
  the Uber TODO is dropped (back to the user's 50/50 of 2026-10-14), the
  Cafe de Palma TODO now asks what the receipts raise, two meals "for 3"
  split between two. Diana's Southwest flight (OAK-SNA Dec 20, $193.44,
  Ruslan's business as advisory travel) falls two days after Ruslan left
  for Dubai: reopened as a TODO, class unchanged. The Islamic Center
  donation rule's note no longer says the monthly debits "stay unclear".
  TODO notes stay 101, no total moved. Docs corrected: `10-sources` is
  not "never generated" (the repeatable tools); `deductions-by-
  counterparty.csv` holds only the car registration today (no rule uses
  `ded-rent`); every row of `manual-open-items.csv`, decision rows
  included, keeps stage 50 PROVISIONAL, which is what the code does (the
  user's call of 2026-10-21 whether it should is still open); bank fees
  expect no receipt; Fonda Modena's spelling. Left for the user: Parakeet
  Cafe's "over $75" is applied per line, so the 06-19 visit is part
  personal ($84.37) and part business ($7.80, $12.98), and the 04-18 and
  05-04 visits exceed $75 as visits but not per line; the Parakeet 11-24
  receipts read "to go" ($144.91) on a line filed as an offsite session;
  the Lyft of 06-30 ($110.23, the day of the LAX departure) is personal
  while the return ride and the Dec 18 ride are business.

- 2026-11-28: Second review the same day, facts against facts (stages
  rerun clean from HEAD; no figure wrong). User's decisions: hotel nights
  with two or three rooms (about $7,280 of the lodging, per the Expedia
  receipts and folios) stay claimed whole at 50/50, and flights stay
  split by passenger; the guest-count question (Pub 463: the taxpayer's
  own meal and a business guest's) is raised for every meal whose receipt
  prints more than two guests, not only the four lines of 2026-10-18:
  TODO on Zaytoon (five receipted visits, 3 to 8 guests), Zaytinya, The
  Hudson Sedona, Zinque (8 each), Kabab City, Milligram, the Azure Palm
  lunch (3 each) and Eureka! Berkeley 09-18 (4), $2,581.75 in all. Left
  open as questions: the Autogrill meals at Dubai airport on Dec 26, the
  evening the children were in transit there (Emirates EK216 landed
  19:30, flydubai FZ 967 left 23:10 with all six), in the Autogrill
  rule's TODO; the 08-09 leg of the Grand Canyon trip, routed Sedona to
  Lake Havasu direct (233 miles) while the Zinque receipt photo places
  the car in Scottsdale at 16:52, in the trip's TODO note. The Grand
  Canyon rule note's sum corrected ($364.38). TODO notes 101 -> 109; no
  total moved. Found and not acted on: the Crazy Horse Campgrounds $35 of
  08-10 reads as a day-use fee, not a night; Peet's at Oakland airport
  05-08 is Ruslan's alone; no ticket to Dubai for Ruslan and Elisa and no
  Dubai hotel is in the data (Chase 6768?); `8deff6faacd9` and
  `98fa34eea315` have a note in both the rule and `manual-notes.csv`;
  the README, docstring and prompt mismatches against the code listed in
  that review (home office "differ" vs "agree", stale-pattern condition
  of COMPLETE, zero formula results, partial refunds, the resolver's
  retry and run-once claims).

- 2026-11-28: Third review the same day, rules against principles. User's
  decisions: the four `ded-medical-supplements` vendors (Wild Forest
  Herbs, Health Supply, Allday Supplement, Queen of the Thrones,
  $1,800.26) stay medical while the Fullscript orders and the other
  Schwab supplement vendors stay `not-relevant` (made `not-relevant`
  and reinstated the same day); Hello Interview and
  LeetCode are inexpensive sources of software development advice,
  Ruslan's business expenses (LeetCode's TODO dropped, the job-search
  clause removed from the profit-motive open item); Pearson stays TODO,
  the user does not remember the purchase. README no longer says that
  receipts never change a class or that a missing receipt disqualifies
  nothing: the Parakeet and Eureka! rules decide by receipt, and that is
  the user's rule; the scripts still derive no class from one. TODO notes
  109 -> 108; no business total moved. Proposed, awaiting the user: FINAL
  only when `open-questions.csv` is empty (every kind blocks, severity
  only orders).
- 2026-11-28: Deduction rules got an optional `deductible_formula`
  (user: the deductible part of the registration is just the $75), same
  grammar as the business formulas, blank = the whole amount, `=0` = kept
  for the record with nothing deductible (cold review), absolute
  dollars only on a `tx_id` rule; stage 40 writes `deductible_amount` on
  every row of a deduction class (a linked refund or add-on takes the
  parent's share) and stage 50's donations, medical and deductions
  reports gained a `deductible` column next to `total`; the log line
  reports the deductible sums. The DMV rule has `=75`: other deductions
  75.00 of 327.00 paid; donations and medical unchanged. The column is
  also where an HSA-reimbursed part of a medical bill will come out
  (next step 8). The rules file gained the column on every row.

## Facts for later stages

- Receipt thresholds for tax year 2025, verified 2026-10-14 against the
  2025 editions on irs.gov: $75 for non-lodging business expenses (Treas.
  Reg. §1.274-5(c)(2)(iii)(A); Pub 463 ch. 5 "your expense, other than
  lodging, is less than $75"); lodging always; medical no threshold (Pub
  502 "keep records"); donations $250 for a written acknowledgment (IRC
  §170(f)(8), Topic 506), bank record below. Table with wording in README
  "Receipt thresholds, tax year 2025". Pub 463 for 2025 is the edition
  marked "For use in preparing 2025 Returns".
- Citi loan 3314 statement of 2026-01-27 states $3,458.37 interest paid in 2025.
- Tower FCU statements (one PDF a month covers both loans, filed under
  `towerfcu-loan-63959/statements/`): Bill Consolidation 63959 at 7.99%,
  $1,556.55 interest in 2025, balance 21,539.06 -> 16,993.25; Honda
  Odyssey 00210 at 2.99%, $310.18. Tower's Tax Information page
  (`misc/screenshot-2025-interest.png`) shows the same two figures.
- Honda Odyssey odometer: 90,021 on 2025-01-02 (photo taken during the
  drive home from Flagstaff, `2024/Data_Processing/inputs/vehicles/Mileage
  2025-01-02.jpeg`), 107,378 at the end of 2025 (user 2026-10-15, no
  photo on file). Start of the year 89,807: the photo (copy in
  `10-sources/shared/vehicle/`) was taken on I-17 near Camp Verde (EXIF
  GPS), 61 road miles past the Days Inn Flagstaff, after the 153-mile
  01-01 leg, so 90,021 - 153 - 61. Miles driven in 2025: 17,571. Schedule
  C Part IV per person (2026-10-18, venues settled): business 6,499,
  commuting 0, other 11,072 (the spouse's business miles are "other" on
  one's own form), total 17,571; both people's business miles together
  12,998 (74.0% of the total). The forms get whole miles (6,499 each,
  exact); the FasTrak share and its stage 50 check use the same 12,998.
- For 2026 (user's plan, discussed 2026-10-15; not a 2025 item, a 2025
  payment can no longer be made on the cash method): Elisa may pay Ruslan
  for business consulting, about 30% of her net Stripe proceeds. On the
  return: Elisa "Business consulting" under Legal and professional fees
  (Schedule C line 17), Ruslan business income (line 1, like
  `biz-income-receipts`), with a 1099-NEC by January 31. Needs a written
  agreement signed before the work, a fee an outside consultant would
  charge, and real payments from her business account; for spouses on a
  joint return the effect is mainly SE tax (it also decides whether
  Ruslan's Form 8829 carryover becomes usable), so it must have substance. Ask
  the CPA (alternatives: qualified joint venture or partnership).
- 2024 Forms 8829 (`2024/2024_TaxReturn.pdf` pages 19-20, rendered):
  Ruslan 276 of 2,192 sq ft = 12.59%, Elisa 168 of 2,192 = 7.66%; the
  rules use exactly these fractions, recorded in `manual-home-office.csv`. Both Schedules C showed a loss (-28,231 and
  -3,445), so no home office deduction was allowed and the operating
  expenses carried over to 2025: Ruslan $7,563, Elisa $4,602 (line 43).
  TurboTax brings them forward from the 2024 return; check that its home
  office section shows these two figures. Ruslan's 2025 Schedule C is again a loss, so his home
  office deduction will again be limited and carried forward.
- Citi exports cover only the last 18 months; download them early next year.
- `40-classification/manual-receipts.csv` has CRLF line endings (its first
  draft came from `csv.writer`); rewriting it through Python text mode turns
  every line into a diff. Keep CRLF, or normalize it in a commit of its own.

## Next steps

1. Receipt pairs review with the user (built 2026-10-14, draft not yet
   reviewed): read `40-classification/receipts.csv` top to
   bottom (30 unpaired rows first as of 2026-10-17, then the pairs; the ones with a note are
   the judgment calls: T-Mobile July bill vs autopay, Mill Rose Inn quote vs
   charge, Hotel Caza OneKeyCash, Box declined attempt, Costco and Cursor
   without an amount, Uber and flydubai AED; the trip folders' 29 rows are
   paired too). The loose non-email receipts joined the table 2026-10-15
   and stage 40 now refuses an unlisted receipt file.
   `relevant-without-receipt.csv` (122 rows: lodging, medical, and the
   meals over $75 the sweep made business) shows where evidence is still
   missing; a receipt is optional.
2. Classification review with the user, in this order (everything is a
   rule in `manual-classification-rules.csv`; `classification.log` lists the
   TODO rules; no row is unclear since 2026-10-15):
   a.-c. Money in from individuals, unexplained money out, Elisa's
      practice: settled 2026-10-15, every line still unclear is
      `not-relevant` (user), the open question kept in each rule's note
      (PayPal $9,023, Unum $1,275, Chase accounts 9711 / 3191, Zelle to
      713-992-7565, Amprenta LLC, Uline, the Schwab supplement vendors,
      Spotlight Humanity, Idemclub, Maria Elena Torres, Viktoriia Korneeva).
   d. Islamic Center of Irvine: settled 2026-10-15 (monthly $320/$100
      unrelated, the rest donations).
   e. Flights: settled 2026-10-15 by passenger (Ruslan's or Elisa's share
      of a ticket is business travel, tickets without them unrelated).
   f. Devices: settled 2026-10-15 (Micro Center unrelated but the adapter).
   g. California DMV: settled 2026-10-15 ($75 vehicle license fee of the
      personal car, Schedule A; `deductions-by-counterparty.csv`).
   h. The 108 TODO notes in `classification.log` (2026-11-28): hotels
      50/50 per trip and card interest from 2024, the sweep drafts
      (trip meals and trip parking, local cafes as meals,
      personal-by-precedent merchants, Pearson and the
      Kleppmann book) and the review questions (TurboTax, FreeTaxUSA,
      Costco, the Bright Angel, Oz Korean BBQ and Cafe de Palma meals,
      Diana's Southwest flight); Box, T-Mobile, the foreign pharmacies,
      flydubai and Delta are settled (2026-10-15). Dropping the TODO prefix accepts a draft;
      changing the class rejects it; "accept all trip meals" or similar
      is enough for Claude to strip the prefixes in bulk.
   i. Year boundary: settled 2026-10-15, the record date the export gives
      governs (the bank's posting date, a card export's transaction date;
      see the agreements and the decisions log); nothing excluded, the 2024 return deducted no
      donations.
   j. Device business-use shares: Elisa's iPhone 16, iPhone 14 and MacBook
      are at 100% while T-Mobile service is a flat $40 a month per person
      (2024's rate, settled 2026-10-15); the IKEA pillow is
      personal. Expensing items near $1,000 relies on the $2,500 de minimis
      safe harbor election (statement with the return): confirm with the CPA.
      The iPhone 16 cost ($1,137.95) is net of the $370 trade-in of an
      iPhone 13 Pro Max: if that phone was expensed in 2024 the trade-in is
      a disposition and the cost would be the gross $1,507.95; if it was
      personal, the net figure is right (cold review 2026-10-15). Also: who
      uses the renewed iPhone 14 bought 16 days after the iPhone 16 Pro Max;
      if a family member, it is personal.
   k. Personal loan interest (2026-10-15): Tower Bill Consolidation
      $1,556.55 and Citi Personal Loan 3314 $3,458.37 are drafted as
      Ruslan's `biz-interest-loan` at `=amount` (TODO in
      `10-sources/shared/manual-loan-interest.csv`). The deductible part is
      what the loan proceeds paid for in the business (interest tracing):
      what did each loan consolidate or fund, and whose business? The SST
      personal loan (about $565 a month) is the third: its interest is
      excluded until the user obtains its 2025 statements; then enter the
      figure in that file and give it the same class and formulas.
   l. From the 2024 comparison (2026-10-15): T-Mobile settled (flat $40
      per person per month as in 2024, see the decisions log). SST interest,
      2024 deducted it; its 2025 figure needs the same portal print-outs
      (Transaction Details pages, history filter "All", printed to PDF;
      see `2024/Data_Processing/inputs/loans/SST/README.md`), and whether
      a Coding Dojo share still applies. Discover and SoFi: paid off in
      2024? No 2025 payments are in the data.
   m. Victor Babalau retreats ($14,016, 50/50, the largest deduction on
      either Schedule C): held in Spain; the user's §274(h) reason
      (2026-10-17): the event's particular experience and benefits are not
      easily available elsewhere. Still to file: the program description
      (what made it unique, dates, place, organiser) and an invoice or
      confirmation naming Ruslan and Elisa as attendees; with them the
      reason is evidenced, without them it is only stated. For the CPA:
      the July Istanbul and Spain trip's travel costs (flights, lodging,
      meals) follow the foreign-travel allocation rules too (a trip over a
      week with personal days is allocated by days).
3. Trip attribution of transactions (which spending belongs to which trip)
   was tried and dropped as not worth it for the return; the trips file now
   covers what the mileage deduction needs. The user said all 2025 trips in
   the data were business trips, naming the six with hotel receipts
   (Arizona Jan, Istanbul+Spain Jul, Bay Area Jul, Arizona+Nevada Aug,
   Desert Hot Springs Sep, Dubai Dec); `manual-trips.csv` holds 13 driven
   trips, the nine others being Bay Area runs (Jan 23 Oakland, Feb 19
   Berkeley, Apr 25, May 16, Nov 3 and Nov 19 Mountain View, Aug 21
   Oakland, Sep 16 San Francisco, Oct 14 Emeryville), each still TODO in
   step 6; the flown May 7-8 Sunnyvale trip is in no trips file.
4. Receipts still missing on trips: the direct Azure Palm Hot Springs
   booking of 2025-09-09 ($336.00 plus the property charges on 09-10 to
   09-12) has no receipt (user noted it); `relevant-without-receipt.csv`
   lists it. (Expedia 73275912952075, Signature Inn Oakland, charged and
   refunded 2025-10-17: settled 2026-10-15, the refund-status email is
   filed and paired with both halves.)
5. Photo receipts review with the user: the trip restaurants (Istanbul,
   Catalonia, Las Vegas, Sedona, Scottsdale, Lake Havasu, Bakersfield, San
   Jose, Palm Springs, Dubai) are `biz-meals` 50/50 (user 2026-10-14, Zinque
   moved from not-relevant); First Choice Hearing and the USPS passport fees
   are personal; the four trip taxis (Istanbul, Roses, Esplugues,
   Vallirana) are `biz-travel-transport` 50/50; the local meals (Finney's
   Crafthouse, Sisterita, Palace Hotel, RH Newport Beach, Kabab City,
   Shutters, Milligram) are `biz-meals` 50/50; Eureka! is business only
   for its three receipted visits (SLO Jul 19, Berkeley Sep 18 and Oct 18,
   by tx_id), the other 21 visits are personal; Parakeet Cafe is business
   for the receipted visits and for every visit under the $75 receipt
   threshold, personal for the four unreceipted visits over it (by
   tx_id); Zaytoon is business for all 8 visits (user 2026-10-14, revised
   twice);
   Uber (all 2025 rides are
   the Dubai trip) is `biz-travel-transport` 50/50 by default, and the five
   Lyft rides with trip receipts (LAX Jul 11, California Jul 18, San
   Francisco and Santa Clara Sep 18, LAX Dec 18) by tx_id while the Lyft
   default stays not-relevant; Yotel Istanbul Airport (Jul 2, EUR 135) is
   `biz-travel-lodging` 50/50; Zaytoon is `biz-meals` 50/50 vendor-wide,
   Parakeet Cafe by default with the four exceptions and Eureka! by
   exception only, as above (user 2026-10-14; Zaytoon and Eureka! moved
   from the 2024 not-relevant rules); the photo of another owner's DMV
   registration card was removed as irrelevant (user 2026-10-14; 52
   photos remained, 53 since the Urth Caffe photo of 2026-10-15). Open
   from the photos: the small Azure Palm lines ($7.05, $13.05) still sit
   under the lodging rule; the Maswik cafe is a trip-meal draft and the
   Grand Canyon gift shops a not-relevant draft since 2026-10-18.
6. Trips review with the user: `10-sources/shared/manual-trips.csv`, trip
   by trip (13 trips, all TODO). Audited against fuel, parking and meal
   receipts 2026-10-15 (see the decisions log): every remaining trip shows
   road fuel on the route; the August loop agrees with its stays once card
   posting lags are allowed for. Still open: a photo or service record of
   the year-end odometer would back the 107,378 the user gave. Local
   offsite drives (`manual-local-trips.csv`, 231 days): settled
   2026-10-18, no venue question left; a new one shows in `python3
   10-sources/tools/resolve/resolve.py remainder` and is answered with
   `resolve.py answer "<key>" "<address>" [maps-link]`. The 2024-derived rules that classed Grand Canyon shops and Havasu
   Adventure Co as lodging were redrafted on 2026-10-18 (TODO). 2024 had
   15,596 business miles over 38 trips, split equally.
7. Money between our accounts does not fully net (`50-totals/transfers-net.csv`,
   per class since 2026-10-15): transfers +3,499.00, which is exactly Chase
   Account 1123 (a family member's account outside the data, user
   2026-10-15); card payments +4,496.18: Synchrony and its TJX card
   $1,029.24 (a card not in the data; is its spending relevant?) and Chase
   cards, $18,520.76 paid from checking (Chase Card 4783 $9,276.76 from
   Chase checking, "Chase Credit Card" $9,244.00 from Citi checking, card
   not named) against $15,053.82 credited on card 4783, $3,466.94 apart: exactly
   the three Citi debits of 01-21 ($40), 03-19 ($250) and 03-25
   ($3,176.94), which pay the Chase United Explorer card 6768, an account
   of the 2024 project (export `Chase6768_Activity...`) with no folder in
   2025, and open all year (Chase checking shows a $95 payment to it on
   11-28, made and cancelled). Download its 2025 export into
   `10-sources/shared/accounts/chase-cred-card-6768/csv/` and classify it
   (review 2026-10-18). Chase Freedom Flex 5066 was in 2024 too and leaves
   no trace in 2025: confirm it was closed. Synchrony: the TJX card and a
   second account (650159008450414, payments from 08-07 declining $50 to
   $41, a financing plan opened about July 2025): identify it; if it is
   CareCredit, the financed bill is a 2025 medical expense at its charge
   date, and the payments are not.
   Loan payments net to zero. The missing accounts are rows of
   `50-totals/manual-open-items.csv`; decide how a known outside account
   should be marked so the verdict can reach FINAL.
8. `50-totals/` (first cut built 2026-10-14): decide what the medical
   deduction needs (by provider? by class?). The HSA comes first: the two
   1099-SA forms show $8,395.51 distributed in 2025 (Optum $7,933.36, Wex
   $462.15). Bills paid with the HSA card (Mastercard 7714, see the Sand
   Canyon Dental receipt note) are not in the data, and bills paid from
   the accounts and reimbursed from the HSA must come out of the Schedule
   A total of $22,528; the 2024 project had a Wex expense export, 2025 has
   none yet (review 2026-10-18; a row of `50-totals/manual-open-items.csv`). Also
   whether the W-2 and 1099 figures should be listed next to the bank
   cross-checks (loan interest is filed from the lenders' figures since
   2026-10-15).
9. Stripe (filed gross from the balance summary since 2026-10-15): the
   $636.40 advance is settled (2026-10-15): Stripe's advance /
   advance_funding pair for an Instant Payout made before its charges had
   settled, not Stripe Capital, net zero, no tax effect. The itemized "Balance change from
   activity" download would name it and list the 61 charges and 47 fees
   line by line, a stronger base than the transcribed totals. Confirm with
   the CPA the refund on 27a vs Schedule C line 2. No 1099-K is expected
   anyway (2025 threshold $20,000 and 200 transactions; 61 charges).
   Fullscript ($797.08, filed as received) is over the $600 1099-NEC/MISC
   line: expect a form and cross-check it.
10. Open items live in `50-totals/open-questions.csv`, by severity (1 an
   inconsistency between recorded facts, found in code; 2 data known to be
   missing; 3 a draft or decision to confirm) with the money at stake, and
   the items no input row owns in `50-totals/manual-open-items.csv` (the
   Chase 6768 and Freedom Flex cards, the Synchrony account, the HSA
   reconciliation, and two CPA questions: Ruslan's profit motive and the
   meals' business purpose). Work the list top-down; a settled row is
   deleted and its decision logged here. The review findings of 2026-10-18
   that had a key became TODO rules (TurboTax, FreeTaxUSA, the Costco
   membership, the Bright Angel and Oz Korean BBQ dinners, the Cafe de
   Palma meals in Dubai, the Citi interest), inconsistencies the code now finds (the
   meters parked away from the day's session, the duplicate Uber receipts)
   or `travel-day` questions (the May 7-8 Redshift sessions on the days
   Ruslan flew out and back). Receipt gaps stay in stage 40's files (step
   1).
