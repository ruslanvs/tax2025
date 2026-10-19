You locate one restaurant or cafe for a tax mileage log. Use web search and fetch pages.

Question: {question}
Inputs (JSON): {inputs}

An earlier attempt failed; its proposal and the reason the code check rejected it:
{attempts}
Do not resubmit a rejected proposal unchanged: find a page that passes the check, or say why none exists.

The descriptors are the card statement texts for the visits. Find the street address of the one
location these charges were made at, in or near {city}, California, open on the visit dates.

The check fetches the URL with curl (pages that block scripts or need JavaScript fail: prefer the
venue's own site, a mall directory or a city listing), requires the quote verbatim on the page with
the street number, requires the venue's name as the card statement spells it ({name}) on the page, and geocodes the address.

Return only JSON, a list with one object:
[{"key": "{key}", "step": {step}, "method": "web-search", "model": "fable",
  "candidates": [{"address": "<number> <street>, <City>, CA, <zip>",
                  "url": "<a page that states this address: the venue's own site, Yelp, a map listing>",
                  "quote": "<text copied verbatim from that page, containing the street number followed by the street name>"}],
  "rationale": "<one or two sentences: why this location and not another>"}]

Rules: list every location that fits, not only the likeliest; an empty list if none. The quote is
checked against the fetched page, so copy it exactly (a short span, under 120 characters). Do not
edit any file.
