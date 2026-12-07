"""News-type classification for Godel documents.

Pass 1 (rules): sourceTypes (press_release, regulatory_filing, broadcast_transcript...) and title
patterns -> earnings/guidance, M&A, product/launch (e.g. GTA VI dates), regulatory/FDA/trial readout,
export controls/policy (ASML), analyst rating/price target, management change, litigation,
capital return, macro/sector wrap (usually not idiosyncratic), broadcast/TV noise.
Pass 2 (optional): local LLM (Ollama) or API LLM labels for titles not caught by rules,
multilingual (en/zh/ja/ko/nl/es...). Labels are stored append-only with model + prompt hash.
Dedup: near-duplicate titles across languages/outlets are clustered (first-seen time kept) so a
story syndicated 40 times counts once, timed at its first appearance.
"""
