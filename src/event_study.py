"""Intraday event study around each Godel document.

Event time = doc.publishedAt (UTC, second precision; some sources add ms, some are rounded to the
minute, see docs/godel_notes.md). Event minute = first full bar whose open >= publishedAt.
Windows: [-30, -1] pre-drift check; [0, +1], [0, +5], [0, +15], [0, +30], [0, +60], [0, +120].
For each event: CAR vs index and CAR vs universe, plus abnormal volume (vs same-minute-of-day median).
Clustering: docs within 5 min of each other about the same stock are grouped into one episode;
the episode is labelled by its earliest doc and the union of its news types.
Idiosyncratic episodes (the other direction): |CAR_15| above the 99th pct of non-news windows;
map each to news in [-10, +2] minutes to find which moves have news and which don't.
Inference: per news type, mean/median CAR, hit-rate of sign, t-stat with day-clustered SEs,
and a placebo distribution from random non-news minutes with matched time-of-day.
"""
