You locate one restaurant or cafe for a tax mileage log. Use web search and fetch pages.

Question: {question}
Inputs (JSON): {inputs}

The descriptors are the card statement texts for the visits. Find the street address of the one
location these charges were made at, in or near {city}, California, open on the visit dates.

Return only JSON, a list with one object:
[{"key": "{key}", "step": {step}, "method": "web-search", "model": "sonnet",
  "candidates": [{"address": "<number> <street>, <City>, CA, <zip>",
                  "url": "<a page that states this address: the venue's own site, Yelp, a map listing>",
                  "quote": "<text copied verbatim from that page, containing the street number followed by the street name>"}],
  "rationale": "<one or two sentences: why this location and not another>"}]

The page must also carry the venue's name as the card statement spells it ({name}).

Rules: list every location that fits, not only the likeliest; an empty list if none. The quote is
checked against the fetched page, so copy it exactly (a short span, under 120 characters). Do not
edit any file.
