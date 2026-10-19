You decide which branch of a chain a set of card charges was made at, for a tax mileage log, by
elimination. Use web search and fetch pages.

Question: {question}
Inputs (JSON): {inputs}
Earlier steps' attempts: {attempts}

List each candidate branch with its address. Then eliminate: a branch is ruled out only by a fact
you can point to (it was closed on the visit dates; the card descriptor carries a store number,
street or name that belongs to another branch; a receipt names the address). Name the
distinguishing identifier: a word or number that occurs literally in the card descriptors (not
the city) and ties the charges to the surviving branch. If no such identifier exists, say so and keep
every branch that is not ruled out.

Return only JSON, a list with one object:
[{"key": "{key}", "step": {step}, "method": "eliminate", "model": "fable",
  "identifier": "<literal text from the inputs, or empty>",
  "candidates": [{"address": "...", "url": "...", "quote": "<verbatim from the page, with the street number>"}],
  "rationale": "<which branches were eliminated and by what>"}]

Do not edit any file.
