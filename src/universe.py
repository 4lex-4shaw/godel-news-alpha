"""Build each target's peer universe: the N index members whose 1-minute returns correlate most
with the target's, over a rolling short window (default 20 trading days, regular session only).

Steps
  1. Load regular-session 1m closes for target + all index members (point-in-time membership).
  2. Log returns per minute; drop first minute of session (overnight gap) and minutes with no trade
     on either side (no forward-fill of returns).
  3. Pearson correlation on overlapping minutes; require >= 70% overlap.
  4. Top-N by correlation, excluding the target itself and share-class duplicates (GOOG/GOOGL).
  5. Universe return = equal-weight (or correlation-weight) average of members' 1m returns.
Re-estimate monthly, using only data before the month (no look-ahead).
"""
import pandas as pd, numpy as np


def minute_returns(closes: pd.DataFrame) -> pd.DataFrame:
    r = np.log(closes).diff()
    first = r.index.tz_convert("America/New_York").time == pd.Timestamp("09:30").time()
    r[first] = np.nan
    return r


def top_correlated(returns: pd.DataFrame, target: str, n: int = 10, min_overlap: float = 0.7) -> pd.Series:
    t = returns[target]
    ok = returns.notna().mul(t.notna(), axis=0).mean() >= min_overlap
    c = returns.loc[:, ok].corrwith(t).drop(target, errors="ignore")
    return c.sort_values(ascending=False).head(n)
