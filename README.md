# 2025 Tax Return

Prepare business and potentially deductible totals for Ruslan and Elisa’s 2025 TurboTax inputs through inspectable, reproducible transformations. Use account transactions as the foundation, receipts as supporting evidence, and manual entries for confirmed missing transactions. Preserve source traceability; TurboTax handles full return preparation.

## Workflow

The numbered folders are the pipeline, in order. Each stage folder holds its
script, any hand-maintained input it needs, and what it produces. Each stage
reads only `10-sources` and the stages before it.

| Folder | Role |
|---|---|
| `00-inbox/` | files not yet sorted |
| `10-sources/` | everything the pipeline reads: downloaded bank exports and statements, one-time statement fills, tax forms, receipts, manual entries. Never written by a stage; the tools in `10-sources/tools/` draft some of it, and the repeatable ones rewrite what they draft |
| `20-unified-transactions/` | stage 20: every account's transactions in one schema |
| `30-counterparties/` | stage 30: a normalized `counterparty` name on every transaction, sorted for review |
| `40-classification/` | stage 40: a `class` on every transaction from one rule file (most specific rule wins), the single review file |
| `50-totals/` | stage 50: the numbers for the returns, aggregated per class, person and counterparty |
| `60-turbotax/` | stage 60: the stage 50 expenses in the shape TurboTax's screens take them (upload summaries, the home office screen) |

Naming rule: a file a human edits carries `manual-` in its name. Everything else
inside a stage folder is written by that stage's script and can be deleted and
rebuilt at any time. Scripts use only the Python standard library and stop with
an error on anything unexpected instead of guessing.

```bash
python3 20-unified-transactions/unify_transactions.py
python3 30-counterparties/name_counterparties.py
python3 40-classification/classify_transactions.py
python3 50-totals/totals.py
python3 60-turbotax/turbotax.py
```

### Sources

Under `10-sources/<owner>/accounts/<institution-kind-last4>/`:

- `csv/` is the export downloaded from the bank and is always used as-is.
- `statements/` holds the PDF statements as evidence.
- `csv-from-statements/<account>__from-statements__<first>_<last>.csv` exists
  only where the export has a gap (Citi exports only the last 18 months; the
  BofA card has no export); the name states the dates it fills. It was produced
  once by `10-sources/tools/extract_statement_transactions.py`, which extracts
  the PDFs, verifies every statement against its printed totals and running
  balances, compares the overlap with the export by date and amount, and writes
  only the tax-year rows the export does not cover. Review it, commit it, and
  re-run the tool only if the statements or the export change (a fill file
  with the same name is overwritten; one with a different name stops the run).
  It needs `pdftotext` from poppler (`brew install poppler`).
- Overlap validation is deliberately simple: the tool compares date and amount
  and prints the differences, and the unify stage warns if a fill row falls
  inside the export's range. Edge cases such as weekend-shifted loan payments
  near the boundary are checked by an agentic cross-check (ask Claude to
  compare the tool's printed comparison, the log and the fill files), not by
  more code.

Manual entries, used only when a transaction is in neither the export nor the
statement fill:

- `10-sources/<owner>/manual-transactions.csv`, columns
  `date,account,description,amount,evidence,note`. ISO dates, same sign
  convention as the exports, and the supporting receipt named in `evidence`.
- `10-sources/shared/manual-donations.csv`, columns
  `date,charity,amount,evidence,note`, for donations with a receipt in
  `donation-receipts/` but no matching bank line.

Elisa's Stripe account is documented in `10-sources/elisa/stripe/`: the
balance summary for the year as downloaded from the Stripe dashboard
(Reports > Balance summary), as CSV and PDF, and
`manual-stripe-activity.csv` (`category,count,gross,fee,net,note`), the
PDF's "Balance change from activity" and "Payouts" tables transcribed, since
the CSV carries only the totals. Stage 50 files the Stripe income from it.

The vehicle's odometer readings live in `10-sources/shared/manual-vehicle.csv`
(one row, the car both businesses use), backed by the photo in
`10-sources/shared/vehicle/`: a compressed copy (2000 px, quality 80, EXIF
kept, the recipe of `import_receipt_photos.py`) of the dashboard photo of
2025-01-02, with the original's location and SHA-1 in the row's note. The
start of the year is derived from it (the photo was taken partway home from
Flagstaff, located by its GPS), the end is the user's year-end reading.

The home office areas live in `10-sources/shared/manual-home-office.csv`
(`person,office_area,home_area,evidence,note`, whole square feet, one row
per person, one home): facts entered in TurboTax as they are. The home
office rules carry each person's share as exactly these fractions
(`=amount*276/2192`, `=amount*168/2192`); stage 50 checks every home office
line against the file and prints the areas in its log.

Loan interest is never on a bank line (a payment mixes principal and
interest), so `10-sources/shared/manual-loan-interest.csv` states each
loan's interest for the year from the lender: `loan`, `account` (the account
folder when the loan is in the data), `interest`, `evidence` (the file under
`10-sources/` that supports the row, normally the statement that prints the
figure), `class`, `ruslan_formula`, `elisa_formula`, `note`. Business
interest (`biz-interest-loan`) carries formulas over `amount` = the
interest, as rules do; the loans whose interest is not claimed (the Tower
Honda car loan, the SST personal loan whose statements are not on file) are
listed as `not-relevant` so every loan's interest is accounted for, and
stage 50 stops on a loan account in the data without a row.

Business trips for the mileage deduction live in
`10-sources/shared/manual-trips.csv`, one row per driven leg: `trip`, `date`,
`from`, `to`, `miles`, `geocoded`, `route`, `evidence`, `tx_ids`,
`ruslan_share`, `elisa_share`, `note`. A trip starts and ends at `Home, ...`,
each leg's `to` is the next leg's `from`, `route` is the Google Maps
directions link that shows the miles, and on the first leg of a trip
`evidence` names, in words, what places you there (the hotel receipts) and
`tx_ids` lists the transactions the trip rests on, space-separated (blank
on the out-of-town trips so far). A relationship lives as a key column in
the file whose row owns it, never inside text: text is for the reader.
The first draft was written once by `10-sources/tools/draft_trips.py` from
the hotel stays: the Expedia receipts (which print the hotel address and
dates) plus `10-sources/shared/manual-stays.csv` for stays booked directly
(`hotel,address,checkin,checkout,evidence,note`). The tool groups
consecutive stays into trips, inserts home before and after, geocodes each
stop with OpenStreetMap's Nominatim and routes it with the public OSRM
router through `curl`; `geocoded` records how precisely each end was found
(`address`, `name`, or `city` centre). Review the draft like any manual file:
add the stops the hotels do not reveal, correct miles against the Maps link,
set the shares, and drop the `TODO` prefix once a trip is confirmed. A blank
line separates trips for the reader; CSV readers skip it. The tool refuses to
overwrite an existing trips file.

The drives from home to local offsite sessions (the home office is the
principal place of business, so they are business miles) live in
`10-sources/shared/manual-local-trips.csv`, same columns, one trip per
session day: Home -> each venue of the day -> Home, `tx_ids` naming the
day's meals and `evidence` their labels (`<counterparty> <amount>; ...`). `10-sources/tools/draft_local_trips.py` writes it from the
`biz-meals` lines and `10-sources/shared/manual-venues.csv`
(`counterparty,match,venue,address,precision,basis,lat,lon,evidence,checked,question,note`:
one address per venue, `match` a regex on the description for chains with
several shops, `precision` address / name / city, `basis` where the address
comes from (user, map, web, document, bank), `lat`/`lon` the door, `evidence`
the link or file, `checked` the date it was verified, `question` an open
question as `<kind>: <text>`). What is open about a venue is derived from
those fields by `10-sources/tools/resolve/questions.py` (an imprecise
address, a basis without the evidence it needs, an explicit question), and a
local trip's note starts with TODO and names the open questions of its
venues; a trip whose venues are all settled reads "offsite session". The visit date is the paired receipt's date, else, for a card
account, the export's date (card exports give the transaction date: on the
Citi card statements every line whose Sale and Post dates differ sits in the
export on its Sale date), else the date in a bank account's card
description, else the bank date. The card export's date is the card's Sale
date: the same day for card-reader payments (`SQ *`, `TST*`), often a day
later for a tipped sit-down meal, so a receipt, required for the larger
meals anyway, is what fixes such a day. Which days get a drive and what
it says is one definition shared with stage 50
(`10-sources/tools/resolve/questions.py`, over the calendar of
`whereabouts.py` next to it): no drive on a day a driven trip
of `manual-trips.csv` touches (the car was on the trip; a coffee on the way
out or back is a detour of the trip's leg), nor for a bank-account line
without a date of its own posted within three days after a trip or absence
(none in the 2025 data), nor when everyone the day's meals are filed for
was certainly away (`manual-away.csv`, below; stage 50 lists such meals as
inconsistencies). A day when a person was certainly away, or flew out or
back (so a session was possible but is to confirm), or whose meals do not
agree on whose session it was, gets its drive with a `TODO away:`, `TODO
travel:` or `TODO shares:` note for stage 50 to surface; a drive's shares
follow its meals (0.5/0.5 when every meal is both people's, 1 when they
are one person's). A meal in Orange County with no venue row stops the
tool. Unlike the trips file it is rewritten on each run, so correct the
venues, trips and absences, not the output.
Stage 50 checks both trip files' `tx_ids`: each id must be a transaction
in the data backing one trip only, on a trip's first leg; a local drive must
name at least one, each still a `biz-meals` line paid out, and its
`evidence` must equal the labels rebuilt from those ids, so the text cannot
drift from the keys. It then rebuilds every session day from the meals and
requires the drives to be exactly what the tool would write today: one
drive per session day and none on other days, the same stops (the meals'
venues), meals, shares and note. Otherwise the run stops and asks to rerun
the tool. Both trip files are required and read strictly (a comma in an
unquoted note is an error, not a truncated row).

Who was away from home when, and where, lives in
`10-sources/shared/manual-away.csv` (`person,from,to,where,evidence,note`,
one row per person and absence, flown trips included; people together
write the same `where`; `evidence` the file under `10-sources/` that dates
the absence: a ticket, a ride to the airport, a booking email). It holds
the absences the car stayed home for; a driven trip is an absence too, read
from `manual-trips.csv` for every person with a share on it, so no date is
typed twice. `10-sources/tools/resolve/whereabouts.py` builds the one
calendar from both for stage 50 and the drafter, and stage 50 writes it as
`50-totals/whereabouts.csv` (`person,from,to,where,car,source`; `car` is
`away` for a driven trip, whose `where` reads `trip <id>`). Each absence is
read two ways: certainly away (the interior
days of an absence or a trip, since on the day of leaving or returning one
can still be home), which a drive from home or a meal at a local venue
contradicts; and travelling (every day a trip or absence touches), which a
meal away from the local venues must fall on. Dates are the granularity:
an absence's first and last days are travelling, not away, whatever the
flight times. Two records that put one person in two places on a day
certainly away by one of them are an inconsistency (the drafter stops on
it); records that only share a boundary day are not.

Donations are otherwise taken from the transaction data like everything else;
the receipts in `10-sources/shared/donation-receipts/` are support, and the
totals stage reconciles the two.

Email receipts are exported from Apple Mail with
`10-sources/tools/export_mail_mailbox.js <account> <mailbox/path> <out-dir>`
(run it as a command; it talks to Mail through Apple events, so Mail must be
open and no Full Disk Access is needed). It writes every message of the
mailbox and its sub-mailboxes as `YYYY-MM-DD__<subject>.eml` with Box-safe
names, into a folder that must be empty. It checks the Subject and Date
headers of each message against Mail's record and the body against the MIME
boundary the headers declare, because Mail sometimes returns another
message's body when a mailbox's index is stale; on a mismatch it stops and
the mailbox needs Mailbox > Rebuild in Mail before a rerun. The 2025
receipts from the Yahoo `Expenses/2025` box are filed by whose expense they
are under `10-sources/<owner>/receipts/email/` (`ruslan` for his business
stack, `elisa` for hers, `shared` for the household, trips and anything
split between the two of them; a receipt that mixes one person's business
item with personal items stays with that person and the rule's formula does
the split); donation receipts go to `10-sources/shared/donation-receipts/`.
Receipts that are not emails (hotel folios, photographed paper receipts,
tickets) sit beside them, one folder per trip under
`receipts/trips/<yyyy-mm-place>/` or by topic such as `receipts/medical/`.
Expedia receipts downloaded from the Expedia site live in
`shared/receipts/expedia/` as `<check-in>__<itinerary>__<hotel>.pdf`; they
are the receipt of record for a booking and replace the Expedia confirmation
emails, which are not kept. Photographed paper receipts live in
`shared/receipts/photos/` as `<date taken>__<original name>.jpg`, compressed
copies (at most 2000 px on the long side, JPEG quality 80, EXIF kept) made
once by `10-sources/tools/import_receipt_photos.py`, which also writes
`shared/receipts/photos.csv`: one row per photo with the time taken and its
offset, latitude, longitude, device, size before and after, and the SHA-1 of
the original. The originals are not kept (decision 2026-10-14: a receipt has
to be legible, and the copies are; the SHA-1 identifies the source a copy
was made from). The tool needs exiftool and ImageMagick (`brew install
exiftool imagemagick`) and checks every photo before writing anything. A file whose bytes equal an attachment of a
filed email is a copy and is not kept either, the email being the source of
record; stage 40 stops when a listed file duplicates an attachment of a
listed email. Every file under a `receipts/` or `donation-receipts/` folder
(CSV files and dotfiles aside) must have a row in `manual-receipts.csv`, or
stage 40 stops and names it, so no filed receipt goes unnoticed. Two documents about the same
booking of different kinds (a receipt and a folio, a confirmation and a
bill) are both kept and both paired. A receipt whose owner is not decided
yet would wait in `00-inbox/`.

### unified-transactions.csv conventions

One row per transaction across every account, in one schema. It is the single
list all later stages start from.

- `amount` is signed from the account's point of view: negative = money leaving
  the account (purchases, payments made, transfers out), positive = money arriving
  (income, refunds, payments received by a card or loan). `direction` is `out`
  or `in`, and empty for a zero amount.
- `owner` and `account` come from the folder path under `10-sources/`;
  `account_kind` (checking, savings, credit-card, loan, manual) from the folder name.
- `date` is the record date as the export gives it: the bank's posting date
  for bank accounts, the transaction date where a card export gives one;
  `post_date` is kept where the export has it separately. It decides the tax year (cash
  method, decision 2026-10-15): a December purchase that the bank records in
  January belongs to the next year, in both directions (for donations
  this follows Pub 526: a bank-account payment counts on the date the
  bank pays it, as its statement shows). A line a prior year's return
  actually deducted by its receipt date would get a `tx_id` rule making
  it `not-relevant` here.
- `source_kind` says where a row came from: `export`, `statement` or `manual`.
  `source_file` + `source_row` point at the exact line in that file; for
  statement rows the extracted CSV also names the PDF and its text line.
- `source_category` and `source_type` carry whatever the source offers: the
  bank's own category and type labels for exports; for statement rows the
  merchant category Citi prints (BofA: the statement section) and the PDF file
  name; for manual rows the evidence file.
- `tx_id` is a 12-hex SHA-1 of owner, account folder name, the raw cells of the
  source row, and a counter for identical rows in the same file. It does not
  depend on file names, row order or other rows, so re-exporting the same data
  keeps the ids. It changes only if the bank changes the row itself; note that
  Chase, Schwab, Capital One and Tower rows include a running balance, so a
  backdated correction shifts the ids of every later row in that account.
- Status columns are enforced where the bank exports one (Citi `Cleared`,
  Schwab and Tower `Posted`); anything else stops the run.
- Signs are checked, not only converted. Each parser rejects a raw sign its
  format does not use: a negative Citi Debit or a positive Citi card Credit,
  a negative Schwab or Capital One amount, a Chase card or Apple Card type
  whose sign disagrees with the amount (or a type with no known sign), a Tower
  type that disagrees with the amount. Where a file carries a running balance
  (Chase, Schwab, Capital One, the Citi statement fills), each balance must be
  the previous one plus the amounts in between; the log names each file
  checked. Loans are exempt: their balance moves by the principal only.
- Only transactions dated in the tax year are kept; the log lists what was dropped,
  per-file totals and date ranges for cross-checking against statements, and
  accounts with no data.
- Sort order: date, owner, account, source file, then the bank's own intra-day
  order read chronologically (newest-first exports are reversed; an export that
  is not sorted by date stops the run). Re-exporting the same data keeps the
  order; new rows slot in without reshuffling the rest.

### Counterparties (stage 30)

`30-counterparties/manual-counterparty-rules.csv` maps description patterns to a
normalized counterparty, the other side of the transaction: a merchant, an
employer, a charity, a person, or one of our own accounts for transfers.
Columns `pattern,account,counterparty,note`: `pattern` is a regular expression
searched case-insensitively in the description, `account` an optional
regular expression on the account folder name. Patterns are used verbatim
(use `\b` for word breaks; surrounding whitespace is an error). Every rule
that matches a row must agree on the name, otherwise the run fails; rule order
only decides which agreeing rule is credited in `counterparty_rule`.
Names are the business or person only, without city or store number, so one
merchant sorts together; the description keeps the detail. Conventions:
- Transfers between our own accounts name the account on the other side when
  the description identifies it (`Citi Checking 7055`, `Schwab Checking 155`);
  when it does not, a generic name says so (`Citi Card Payment`,
  `Ruslan Suvorov (own transfers)`), to be paired by date and amount later.
- A few deliberate buckets stand in for interchangeable one-off merchants
  (`Gas stations`, `Parking and transit`) and for transaction types with no
  counterparty in the description (`Cash deposit`, `Check`). Everything else
  is a single business or person.

`transactions-by-counterparty.csv` is the unified list reduced to the review
columns, ordered for scanning: `counterparty`, description, amount, date,
account, owner, direction, then `counterparty_rule` and `tx_id` for lookup.
Balance, bank categories and provenance stay in the unified list, joinable on
`tx_id`. Rows sort with unmatched first,
then by counterparty, then in unified order, so the sort is stable and only
moves where names change.
`unmatched-descriptions.csv` groups what still has no rule, most frequent first;
rules are drafted from it in batches. Personal one-offs may stay unmatched.

### Classification (stage 40)

`40-classification/manual-classes.csv` is the closed list of classes a
transaction may get, carried over from the 2024 return: `class` is the key the
rules use, `kind` is business / business-income / income / payment / deduction
/ exclude, `category` is the TurboTax category name, `subcategory` the
description entered under it, `form` the line it feeds. Besides the
tax-relevant classes there are three review markers: `exclude` for transfers
and other non-events, `not-relevant` for lines evaluated as having no effect
on the return (personal spending is personal only if it is not deductible;
one rule per counterparty, no finer taxonomy), and `unclear` for lines
evaluated but pending information, with the question in the rule note.
Private money with individuals (loans, repayments, purchases for others) is
`not-relevant` like any other line without an effect on the return. The kind is what the scripts act on (shares, relevance,
the review verdict); category and subcategory only label the reports. A
blank class means not yet reviewed, so the review is done when no blanks
remain. The
Ruslan/Elisa split and the business share belong to the rules, not to the
class.

`manual-classification-rules.csv` holds every rule, all of the same shape:
columns `counterparty,pattern,account,direction,tx_id,class,ruslan_formula,
elisa_formula,deductible_formula,note`. The first five are predicates, each optional, at least
one required: `counterparty` is the exact stage 30 name, `pattern` a regex on
the description, `account` a regex on the account folder, `direction` in/out,
`tx_id` one transaction. A rule matches a row when all its predicates hold.

**Precedence is one principle: the most specific matching rule wins**, where
specificity is the number of predicates set, and `tx_id` outranks everything.
Among equally specific rules, one naming a counterparty wins outright over
one that does not; rules still tied after that must agree on class and formulas
or the run stops. Read in practice: "Chipotle -> not-relevant" (one
predicate) is the everyday default; "Fullscript, direction=out ->
not-relevant" (two) refines a vendor for its orders; a `tx_id` rule decides
one transaction regardless.
A rule with only pattern, account or direction predicates is legal and is
tested against every row, so one with two predicates outranks every
one-predicate counterparty default it matches: add such rules deliberately.
The output's `class_rule` column shows the winning rule as its predicates
with values (long patterns and account regexes cut to a prefix), so searching
the rules file for that text finds it.

Business and business-income classes carry each person's business amount as
a formula in `ruslan_formula` / `elisa_formula`, evaluated per transaction: `=`
followed by numbers, `amount` (the transaction's absolute amount in USD),
`+ - * /` and parentheses, nothing else. `=amount` is all of it,
`=amount*0.5` half, `=amount*0.25` a quarter, `=(179.99+120.00+119.99)*1.0775`
the business lines of a mixed receipt with their sales tax, `=400/653*amount`
one dish on a foreign receipt, `=452.53` a figure taken as is. A formula
that does not mention `amount` is absolute dollars and is allowed only on a `tx_id` rule,
since it would otherwise apply to every row of a vendor. The results must be
positive and together at most the amount; stage 40 writes them per row as
`ruslan_amount` / `elisa_amount` (up to six decimals, exact for the usual
fractions) next to the formulas, and stage 50 sums those and rounds once per
group. The formula in the rule, with a note naming the receipt lines it
comes from, is the trail for a split receipt. Other classes must leave
these cells blank. A deduction class may carry a `deductible_formula` in the
same grammar: the deductible part of the line (`=75`, the vehicle license
fee inside a $327 registration; later, the part of a medical bill the HSA
did not reimburse), absolute dollars again only on a `tx_id` rule. Blank
means the whole amount; stage 40 writes the result, from zero (a line kept
for the record with nothing deductible: `=0` on a `tx_id` rule,
`=amount*0` for a whole vendor; such a row is not listed as missing a
receipt) to the amount, as `deductible_amount` on every row of a deduction class, and
a refund or add-on linked to such a row takes the same share. Other
classes must leave it blank. Edit the rules, and read the classified outputs that
repeat the formulas, in a text editor: a spreadsheet would try to evaluate
the `=` cells. One transaction may have one `tx_id` rule; a `tx_id` no
longer in the data, or a `tx_id` rule that no longer wins its row, is an
error, because a decision would silently stop applying.

#### Links between transactions

A transaction that belongs to another one is not classified by a rule but
by a row in `manual-links.csv` (`tx_id,related_to,relation,note`), one row
per transaction (a child has one parent; a second row for it is an error),
from which stage 40 derives its class:

- `fee-of`: a bank fee for the related transaction (within 3 days before
  to 7 days after it, same account). A fee is a fee: it becomes
  `biz-other-bank-fees` with the related transaction's formulas when that
  is business, keeps the related class when that is `unclear` or not yet
  reviewed, and is `not-relevant` otherwise.
- `refund-of`: money back for the related purchase (at most its amount,
  within 180 days, same account) takes the purchase's class and formulas,
  so it nets the right expense whatever the vendor's rule says.
- `part-of`: an add-on charge for the related purchase (a seat or bag fee,
  hotel incidentals; the same way as the purchase, within 3 days before to
  30 days after, same account) takes its class and formulas.

A formula proportional to `amount` (zero at zero, doubling with it, like
`=amount*0.5`) is reused as written; any other, an absolute figure or an
offset like `=amount-20`, becomes the parent's computed ratio
(`=amount*452.52845/579.17`). A linked
transaction is not matched against the rules at all (a `tx_id` rule for it
is an error) and cannot itself be the parent of another; `class_rule`
reads `fee-of <tx_id>` and the link's note joins the row's `notes`. The
first batch was drafted from the evidence: a shared wire reference number,
else the same account and day; incoming wire fees and wires paired in
date order, each wire's fee being the next fee posted (within five days);
refunds by the same vendor, equal opposite amount and nearest earlier
charge. Fees with no related transaction (monthly service,
ATM, foreign transaction) are classified by rules like anything else:
business only on an account used for the business, otherwise
`not-relevant`; card interest and balance-transfer fees are
`biz-interest-card`; a fee rebate is a reimbursement, `not-relevant`, not
interest income.

`classified-transactions.csv` is the stage 30 review columns (minus the
stage 30 rule, which stays in the stage 30 file) plus `class`, the
formulas and their results (`ruslan_amount`, `elisa_amount`), a deduction
row's `deductible_formula` and `deductible_amount`, `class_rule`
(the winning rule's predicates with values), `receipt` and `notes`,
sorted for review: unreviewed rows first, then `unclear`, then the
tax-relevant classes grouped by class, then `not-relevant`, then `exclude`;
within a group by counterparty, then in stage 30 order. This is the file to
review; its companion `classified-transactions-by-date.csv` holds the same
rows and columns sorted by date, then counterparty, then stage 20 order
(owner, account, the bank's intra-day order), for spending best judged next
to its neighbours of the same days, such as trips. Fix names in the stage 30
rules and classes in the stage 40 rules, then rerun both.
`unreviewed-counterparties.csv` lists what still has no class, biggest
first. The first cut of rules carries the 2024 decisions over
(offsite-session cafes and domestic hotels
50/50, Ruslan's software stack, 2024's personal categories as `not-relevant`)
and marks everything 2024 cannot answer as `unclear` with the question in
the note.

#### Receipts

`manual-receipts.csv` pairs receipts with transactions, one row per (receipt,
transaction): `receipt` (path under `10-sources/`), `date` (the date the
receipt states; for an email the sender's local day, which can be one day
before the UTC day in the file name), `vendor`, `amount` (what the receipt
says was paid, in USD; blank when it states none), `item`, `tx_id` (blank =
no bank line) and `note`. A receipt may pair with several transactions and a
transaction may have several receipts (a bill and its autopay notice, a
Stripe receipt and the vendor's own); the `receipt` column of the classified
outputs then lists them separated by ` | `. The script checks that the file
exists, the `tx_id` is in the data, the amount equals the transaction's
unless the note starts with `amount differs:`, and the transaction is dated
between 10 days before and 40 days after the receipt unless the note starts
with `date differs:`; a prefix whose difference does not exist is an error
too, so stale notes cannot linger. A row without a `tx_id` needs a note
saying why. The first draft was written by Claude from
the email receipts (amount and date matching, Expedia by itinerary number,
Dubai rides by AED to USD) and is reviewed by hand like any other manual
file. A receipt is evidence and the
scripts derive no class from one: a decision taken because of a receipt,
or because one is missing, is a rule whose note says so.

#### Notes

One note per thing, in the file keyed by it, and nothing repeated:

- a transaction with its own `tx_id` rule is annotated in that rule's
  `note`, formula and reasoning together (what the receipt's lines were,
  why the split, a cross-reference);
- any other transaction, and a receipt file, is annotated in
  `manual-notes.csv` (`tx_id,receipt,note`, at least one key; the `tx_id`
  must be in the data, the receipt a row of `manual-receipts.csv`);
- a `manual-receipts.csv` row says only what the pairing needs: a short
  `item` label and a `note` for the checked escapes or the reason for no
  bank line.

None of it goes into `CLAUDE.md`. Stage 40 carries the notes into the
`notes` column of both classified outputs (the winning `tx_id` rule's note
first, then the notes of the row's links, then the `manual-notes.csv`
notes on the transaction) and of
`receipts.csv` (per file), several joined with ` | `, so the review file
shows a decided row's formula, result and reasoning together.

Both classified outputs carry a `receipt` column. Two reports show the
pairing from each side: `receipts.csv` lists every receipt
row with its transaction's date, counterparty, amount, account and class
and the notes on the file (rows without a transaction first), and `relevant-without-receipt.csv` lists
the tax-relevant transactions that no receipt names and whose class expects
one at that amount; a refund and a purchase it fully refunds are left out,
since nothing net is claimed for them. The class list's `receipt_from` column holds the amount
from which a receipt is expected, blank meaning never. The report sorts by
class in list order, then by the counterparty's total descending, then by
date, so one vendor's missing receipts sit together.

##### Receipt thresholds, tax year 2025

| `receipt_from` | Classes | Rule |
|---|---|---|
| 75 | business expenses other than lodging (bank fees excepted, below) | Treas. Reg. §1.274-5(c)(2)(iii)(A): documentary evidence is required for "any other expenditure of $75 or more". Publication 463 (2025 edition, "For use in preparing 2025 Returns"), chapter 5, Documentary evidence: no receipt needed when "your expense, other than lodging, is less than $75", but a record of amount, date, place and business purpose is still required; the bank line plus the rule note supply it |
| 0 | `biz-travel-lodging` | same regulation and chapter: documentary evidence is required for "any expenditure for lodging while traveling away from home", whatever the amount |
| 0 | `ded-medical-*` except transport | Publication 502 (2025 edition) sets no dollar threshold, only "you should keep records of your medical and dental expenses to support your deduction"; the project keeps every one |
| 75 | `ded-medical-transport` | parking and mileage for medical visits; no threshold in Publication 502, the $75 convention is applied by analogy |
| 250 | `ded-donations` | IRC §170(f)(8), IRS Topic 506: a contemporaneous written acknowledgment is required for a contribution of $250 or more; below that §170(f)(17) requires a bank record or a written communication naming the organization, the amount and the date, which the bank line gives |
| blank | income, taxes paid, bank fees, rent, loan and card interest, mileage, customer refunds, refunds of principal, transfers | evidenced by the W-2, 1099s, statements, the lease, the trip log or the Stripe record, not by receipts |

The mileage rate itself: 70 cents per mile for business use from January 1,
2025, IRS Notice 2025-5 (verified 2026-10-14 on irs.gov).

Strictly, §274(d) and the regulation cover travel, gifts and listed
property; applying the $75 line to every business expense class is this
project's convention, chosen on 2026-10-14, and any class can be made
stricter by lowering its number. Receipts that exist are still paired
whatever the amount; the threshold only decides what the missing-receipt
report lists.

### Totals (stage 50)

`50-totals/totals.py` aggregates the classified transactions into the numbers
the returns need (stage 60 arranges them for TurboTax). Amounts are shown as money spent (an expense of -45.00
counts as 45.00, a refund as -45.00, so refunds net out); `total` is the whole
transaction, `ruslan` / `elisa` each person's business amount as stage 40
computed it from the rule's formula (summed exactly over the group, rounded
to the cent once), reported per
person since each of them files their own Schedule C; the rest of `total` is
personal. Because each
share is rounded on its own, `ruslan + elisa` can exceed `total` by a cent
in a 50/50 group; each share is the correctly rounded figure for its
Schedule C and `total` is entered nowhere. Business classes
feed four files at increasing coarseness, `business-by-counterparty.csv`,
`business-by-subcategory.csv` (one row per class, with its form line),
`business-by-category.csv` and `business-by-person.csv`, which holds only
the two figures that go on the returns. TurboTax's own home office figures
will differ from the pipeline's by a few dollars: Form 8829 rounds each
office's share to two decimals (12.59%, 7.66%), the rules use the exact
fractions (276/2192, 168/2192).
`business-income-by-counterparty.csv`
holds the business income as money received, each person's column being
their Schedule C line 1. Stripe enters from its report, not the bank (see
"Sources"): the gross charges as income, the customer refunds as
`biz-other-refunds` and every Stripe fee as `biz-other-processor-fees`,
all the owner's, so line 1 matches what a 1099-K would report; the run
stops unless the report adds up to the downloaded summary, the balance is
zero at both ends of the year, and its payouts equal the Stripe lines in
the bank data (`excl-processor-payout`) in count and amount. Other income
(Fullscript) is the bank lines as received. `donations-by-counterparty.csv` adds
the rows of `10-sources/shared/manual-donations.csv` (a 2025 date, whole
cents, the charity, and the receipt file under `10-sources/` in `evidence`;
a row that repeats a bank donation is an error) and counts how many rows
carry a receipt, the reconciliation the donation receipts need. `medical-by-counterparty.csv` is a first cut; what
the medical deduction needs is not decided yet. The deduction reports carry
`total` (what was paid) and `deductible` (stage 40's `deductible_amount`
summed and rounded once per group; a manual donation is deductible in
full), and the log line reports the deductible sums (before the 7.5% AGI
floor on medical, which TurboTax applies). `deductions-by-counterparty.csv`
covers the remaining deduction classes (today only the car registration's
vehicle license fee; no rule uses `ded-rent`, all rent is `biz-home-rent`)
with the rows' notes. `mileage-by-trip.csv` and
`mileage-by-person.csv` come from `manual-trips.csv` and
`manual-local-trips.csv` (a trip id in one file only): the script checks the
legs (whole positive miles, dates, the chain from Home back to Home, shares
identical within a trip), leaves out legs dated outside 2025, and reports
each person's miles with the other vehicle figures of Schedule C Part IV:
total miles from the odometer readings in
`10-sources/shared/manual-vehicle.csv` (`vehicle,odometer_start,odometer_end,
commuting_miles,evidence,note`, one car for both; `evidence` a file under
`10-sources`, the odometer photo in `shared/vehicle/`), commuting, and
other = total - own business - commuting, with each person's business miles
rounded down to whole miles (the log names any fraction dropped); the run stops if the total cannot hold
both people's business miles plus commuting. TurboTax applies the standard
mileage rate (70 cents per mile for 2025, Notice 2025-5). A trip whose note starts with `TODO`
keeps the run `PROVISIONAL`. Loan interest comes from
`manual-loan-interest.csv` (see "Sources"): a business row files the
interest with its formulas, any other class is only listed in the log; a
loan account in the data must have a row there, all its rows in
`excl-loan-payment` and pay at least the interest, and a note starting
`TODO` keeps the run `PROVISIONAL`. `transfers-net.csv` nets the
rows of the classes that move money between our own accounts
(`excl-transfer`, `excl-card-payment`, `excl-loan-payment`) per class and
counterparty; each class should net to zero once every account is in the
data, and the run warns while one does not. Payments on a loan outside the
data (the Tower Honda car loan, the SST personal loan) are `not-relevant`,
not `excl-loan-payment`.
`open-questions.csv` (`severity,kind,file,key,at_stake,question`) is the
open items in one list, keyed where they live and sorted so it reads
top-down: severity 1, an inconsistency between recorded facts, which the
run finds from keys and never from a typed label (the whereabouts records
against each other: a person certainly away by one absence or trip and
recorded elsewhere that day; whereabouts against the drives and meals: a
local drive with a share for someone certainly away that day, a meal at a
`manual-venues.csv` venue while a person it is filed for was certainly
away, a meal away from the local venues on a day no trip or absence of a
person it is filed for touches, a meal split between both while they
travelled apart; offsite-session parking without a local drive that day by
the people it is filed for to a venue in the city the meter names, unless
everyone it is filed for was travelling; the same receipt document twice,
same name but for the date prefix and a `__N` suffix, same item label,
paired with one transaction); severity 2, data known to be missing (a
paired class that does not net to zero, and the `missing-data` rows of
`50-totals/manual-open-items.csv`, `key,kind,at_stake,question,note`, for
open items no input row owns: a missing account, a reconciliation; a row
is deleted when settled and the decision goes to the log; an item that has
a key, a rule or a transaction, is a TODO note there instead); severity 3,
drafts and decisions to confirm (venue questions, trips and loans whose
note starts with TODO, stage 40's TODO rules, the file's `decision` rows
such as a question for the CPA, and `travel-day`: a meal at a local venue
on the day a person it is filed for flew out or back, possible but to
confirm). `at_stake` is what the item is worth: the business amount a
draft rule's rows carry, matched as stage 40 matches rules (the deductible
part for a deduction class, the whole amount when the draft says
not-relevant), interest, or miles at the
standard rate; a `decision` row carries no typed figure that a run would
make stale. Unpaired receipts and relevant rows without a receipt are not
in the list; they stay in stage 40's files, below. Anything of severity 1
or 2, and every row of `manual-open-items.csv` (its `decision` rows
included), keeps the run
`PROVISIONAL`; severity 1 and 2 are printed in the log. Groups sort by
class order where they have a class, then total descending. Unreviewed and
`unclear` rows feed nothing. The run ends with `FINAL` only when none
exist, no inconsistency was found, `manual-open-items.csv` is empty, no
trip or loan note starts with `TODO`, no venue question is open and every
paired class nets to zero; otherwise `PROVISIONAL`, with the reasons. TODO notes and warnings are stage 40's verdict, so read both.

#### When is classification done?

Run the three stages and read the last line of stage 40:

```bash
python3 20-unified-transactions/unify_transactions.py
python3 30-counterparties/name_counterparties.py
python3 40-classification/classify_transactions.py
```

It prints `Classification COMPLETE` only when all of these are depleted:

1. **Unreviewed rows: 0.** Every transaction has a class. Rows with no
   counterparty can only get one through a `tx_id` rule or a rule without a
   counterparty, so either name them in stage 30 or decide them here. `unreviewed-counterparties.csv`
   is then header-only.
2. **Unclear rows: 0.** Every `unclear` rule has been replaced by a decision.
3. **TODO notes: 0.** A rule whose note starts with `TODO` is a
   provisional decision (for example the 2024-derived 50/50 hotel rule). Drop
   the prefix once confirmed, or change the class.
4. **Warnings: 0.** No rule names a counterparty that no longer exists and
   every rule wins at least one row (a default fully shadowed by refinements
   is reported); stage 30 likewise reports no stale patterns.

Until then it prints `Classification OPEN` with the four counts.

### Stage 60: TurboTax (`60-turbotax/turbotax.py`)

Stage 60 classifies and computes nothing: it reads the stage 50 reports and
arranges the expenses the way TurboTax's screens take them, and keeps a
copy of `50-totals/mileage-by-person.csv` (the vehicle figures of Schedule C
Part IV) so every file for TurboTax is in one folder. What is typed in by
hand otherwise stays where it lives: business income in
`50-totals/business-income-by-counterparty.csv`, the office and home areas in
`10-sources/shared/manual-home-office.csv` (the prior-year home office
carryovers TurboTax brings forward itself from the 2024 return).

- `expenses-ruslan.csv` / `expenses-elisa.csv`: the summary for TurboTax's
  expense upload ("Add your expenses as-is", one spreadsheet or one summary
  per business): category, description, amount and form per class, meals at
  the full amount (TurboTax applies the 50% limit), without the home office
  classes and mileage, which TurboTax takes in their own sections.
- `home-expenses.csv`: the whole home's rent, insurance, utilities and other
  upkeep such as cleaning (zeros for TurboTax's other fields) for the "Enter
  expenses for your entire home" screen. TurboTax applies each office's
  share from the areas and limits the deduction to the business's income,
  carrying the rest forward; the pipeline's own home office figures use the
  same shares (stage 50 checks them against the areas), so both agree.

The run stops unless each upload plus the person's home office amounts
equals `business-by-person.csv` within rounding, and every Form 8829 class
has a home office field. `turbotax.log` ends with stage 50's verdict, which
these files inherit: while it says `PROVISIONAL`, so are they.

#### Resolving open questions

Venue questions are worked down a ladder before they reach the user
(`10-sources/tools/resolve/`, run by the `resolve-questions` skill):
`recipes.csv` lists the steps per kind, `prompts/` the model prompts,
`resolve.py` the deterministic steps and the checks, `attempts.csv` every
attempt with its outcome (accepted, candidates, failed, blocked), inputs hash,
prompt and rationale. Models only propose; `resolve.py apply` writes a
proposal only if code can re-verify it: the page fetches and carries the
venue's name as a phrase and the quoted address with its street number and
street name; the address geocodes to a door in the city (Census geocoder,
Nominatim with a house number, or an OpenStreetMap object at a receipt
photo's GPS); every receipt photo lies within 150 m. A receipt that prints
the address beats the web (basis `document`). The order: OpenStreetMap by
name in the city, which only confirms an address already recorded (OSM is
incomplete, so one hit never picks a venue; a recorded address missing only
its coordinates gets its door geocoded); Sonnet web search; Fable with the
rejected attempt as input; for a chain branch, Fable elimination with an
identifier that must occur in the card descriptors; then the user, as the
list of `resolve.py remainder`, answered with `resolve.py answer "<key>"
"<address>" [maps-link]` (keyed by venue; a Google Maps link's pin is the
door). A network failure is retried once and logged as blocked, the tool's
limit, not a question for the user. Every settled venue has `lat`/`lon`, and
the drives are routed from them. Stage 50 imports the open-question rules
from `questions.py` (as it imports stage 40's formula grammar), stays
PROVISIONAL while a venue question is open, and stops if a local drive's
stops no longer read as venue rows, or a drive's TODO disagrees with its
inputs (an open venue, a person away that day, meals that disagree on
whose session it was), or its shares are not its meals' (rerun the
drafter).

#### Where the open items live

Every stage keeps what it prints in a tracked log next to its outputs
(`unified-transactions.log`, `counterparties.log`, `classification.log`,
`totals.log`, `turbotax.log`), so a reader who did not run the scripts sees the same
verdicts, warnings and counts. Together with the files they point at, that
is the list of what is left in the data:

- stage 20 log: accounts with no data or data that stops before year end;
- stage 30 log and `unmatched-descriptions.csv`: descriptions still unnamed,
  patterns that no longer match anything;
- stage 40 log: the verdict, every TODO rule with its note, stale rules;
  `unreviewed-counterparties.csv` and the top of `classified-transactions.csv`
  for rows without a class or `unclear`; `receipts.csv` (unpaired rows first,
  each with its reason) and `relevant-without-receipt.csv`;
- stage 50 `open-questions.csv` (`severity,kind,file,key,at_stake,question`):
  the open items in one list, keyed where they live, inconsistencies
  between recorded facts first (severity 1), data known to be missing
  second (2, including the `missing-data` rows of
  `50-totals/manual-open-items.csv`), drafts and decisions last (3:
  venues, trips and loans whose note starts with TODO, stage 40's TODO
  rules, `decision` rows, `travel-day` meals), each with the money at
  stake; the log counts them by kind and prints every inconsistency;
  receipts are not in it (previous item);
- stage 50 log: `PROVISIONAL` or `FINAL`, transfers, card or loan payments
  that do not net (`transfers-net.csv`), trips still `TODO`
  (`mileage-by-trip.csv`), loan interest still `TODO`
  (`10-sources/shared/manual-loan-interest.csv`);
- stage 60 log: each upload plus home office against the business total,
  and stage 50's verdict, which the TurboTax files inherit;
- `CLAUDE.md` "Next steps" for what is not data: receipts to fetch,
  decisions to take, designs not yet made.

Two checks gate copying numbers into TurboTax beyond stage 40's verdict:

- the stage 20 log shows every account covering the whole year (no "no
  data" accounts, no gap before the first export row);
- stage 50 prints `FINAL` (no inconsistency or missing data, nothing
  pending, no trip or loan `TODO`, no venue question or manual open item,
  transfers and card and loan payments net to zero) and `donations-by-counterparty.csv` shows a receipt for every
  charity (`with_receipt` equal to `count`), or the gap is known.

One check lives in no file by design: the overlap between statement fills
and exports is validated by hand (see "Sources"). A tracked log also records
a failed run, with its `ERROR:` line, so it never shows a verdict from before
a broken edit.
