"""Overnight study.

For each trading day d: close_{d-1} = last regular-session trade at/before 16:00 ET;
open_d(k) = VWAP or last price of the first k minutes after 09:30 ET (default k=5).
Overnight return r_on = ln(open_d(k)/close_{d-1}); abnormal vs index ETF and vs universe using the
same-window returns of those benchmarks and a beta estimated on prior overnight returns (60 days).
News set = all docs with publishedAt in (16:00 ET d-1, 09:30 ET d], incl. extended-hours prints.
Features: counts by news type/language/source type, presence of earnings/8-K/guidance, and timing
(post-close vs pre-market). Model: abnormal r_on ~ news-type indicators (OLS with robust SEs),
plus a no-news baseline distribution.
"""
