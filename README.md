# 2025 Tax Return

Prepare business and potentially deductible totals for Ruslan and Elisa’s 2025 TurboTax inputs through inspectable, reproducible transformations. Use account transactions as the foundation, receipts as supporting evidence, and manual entries for confirmed missing transactions. Preserve source traceability; TurboTax handles full return preparation.

## Workflow

The numbered folders are the pipeline, in order. Each stage folder holds its
script, any hand-maintained input it needs, and what it produces. Each stage
reads only `10-sources` and the stages before it.

| Folder | Role |
|---|---|
| `00-inbox/` | files not yet sorted |
| `10-sources/` | everything the pipeline reads: downloaded bank exports and statements, one-time statement fills, tax forms, receipts, manual entries. Written once, never generated |
| `20-unified-transactions/` | stage 1: every account's transactions in one schema |
| `30-counterparties/` | stage 2: a normalized `counterparty` name on every transaction, sorted for review |
| `40-classification/` | stage 3 (planned): rules keyed by counterparty, the tax-relevant subset |
| `50-totals/` | stage 4 (planned): the numbers for TurboTax, including donations reconciled with receipts |

Naming rule: a file a human edits carries `manual-` in its name. Everything else
inside a stage folder is written by that stage's script and can be deleted and
rebuilt at any time. Scripts use only the Python standard library and stop with
an error on anything unexpected instead of guessing.

```bash
python3 20-unified-transactions/unify_transactions.py
python3 30-counterparties/name_counterparties.py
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

Donations are otherwise taken from the transaction data like everything else;
the receipts in `10-sources/shared/donation-receipts/` are support, and the
totals stage reconciles the two.

### unified-transactions.csv conventions

One row per transaction across every account, in one schema. It is the single
list all later stages start from.

- `amount` is signed from the account's point of view: negative = money leaving
  the account (purchases, payments made, transfers out), positive = money arriving
  (income, refunds, payments received by a card or loan). `direction` is `out`
  or `in`, and empty for a zero amount.
- `owner` and `account` come from the folder path under `10-sources/`;
  `account_kind` (checking, savings, credit-card, loan, manual) from the folder name.
- `date` is the transaction date; `post_date` is kept where the bank exports it.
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
- Only transactions dated in the tax year are kept; the log lists what was dropped,
  per-file totals and date ranges for cross-checking against statements, and
  accounts with no data.
- Sort order: date, owner, account, source file, then the bank's own intra-day
  order read chronologically (newest-first exports are reversed; an export that
  is not sorted by date stops the run). Re-exporting the same data keeps the
  order; new rows slot in without reshuffling the rest.

### Counterparties (stage 2)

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
