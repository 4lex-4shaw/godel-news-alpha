# Godel API: what we found (probed 2026-12-07)

* Endpoint `GET https://api.godelterminal.com/v1-beta/documents`, bearer `godel_sk_...`.
* **Rate limit: 60 requests/min per account** (`x-ratelimit-limit: 60`, `x-ratelimit-remaining`,
  `x-ratelimit-reset` in seconds; 429 body says "Retry in Ns"). Max `limit` = 200 docs/page.
  The puller sleeps 1.05 s between calls and backs off on 429/503.
* Symbol venues: `TTWO:US`, `ASML:US`, `ASML:EU` (ASML's European line is `ASML:EU`, not `:NA`/`:AS`;
  both resolve to the same instrument set), `LLY:US`.
* **Archive depth (earliest doc tagged to the symbol):** TTWO:US 2026-10-16T21:20Z,
  ASML:US/EU 2026-07-13T11:42Z, LLY:US 2026-05-01T04:00Z. Untagged text (`phrase=`) goes back a
  little further but very sparsely (a single hit in 2024-10; a handful a month in mid-2026).
  The whole corpus only holds SEC correspondence before ~2026-03. Earliest docs by type:
  business_and_financial_newswire 2026-03-20, general_newswire/press_release 2026-05-05,
  ja 2026-10-07, zh 2026-10-19, nl 2026-10-20.
  => **A 5-year Godel history does not exist.** The usable event window is ~2 to 7 months per stock.
* `publishedAt` is ISO-8601 UTC. Precision varies by source: some carry milliseconds
  (`18:06:51.442Z`), many are whole seconds, and many wires are rounded to the minute (`:00Z`).
  See `godel_inventory.md` for the mix per target.
* The list endpoint is newest-first inside a window and caps at 200, so the puller splits any
  window that returns a full page until each leaf returns < 200 (complete by construction).
* Some non-English titles show mojibake (UTF-8 decoded as Latin-1, e.g. `actualizaciÃ³n`).
  Repair with `s.encode('latin-1').decode('utf-8')` when that round-trips.
* Per-target union (symbol + multilingual phrase queries, deduped by id): see `godel_inventory_by_target.md`.
  Phrase "リリー" (ja) is noisy (generic "lily", e.g. trademark *LILY HALL*), so filter by the LLY ticker/entity.
