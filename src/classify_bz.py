"""Benzinga-aware classification for study v2: the v1 regex classifier on the (HTML-unescaped) title,
plus deterministic Benzinga channel mappings, plus categories that only exist in Benzinga's feed
(auto-generated filler, options flow, insider/13F holdings, short interest).

Rule order: if the title matches an auto-filler template the story gets only `auto_filler`
(these are machine-written evergreen pieces with no new information).
"""
import re
from .classify import classify as v1_classify, sentiment, _rx

FILLER = _rx(r"Price Over Earnings Overview", r"\bP/E Ratio\b", r"Invested In .* Years? Ago", r"Would Have Made Owning",
             r"Stands With Analysts", r"\bShort Interest\b", r"Short Sellers? (Are|Is)", r"Unusual Options Activity",
             r"Options Activity", r"Smart Money Is Betting", r"Whales", r"Options Trading", r"Peer Analysis",
             r"Industry Comparison", r"Competitor Analysis", r"Insights Into .* Performance", r"A Look Into .* Debt",
             r"Analyst Ratings For", r"Earnings Preview", r"Analyst Expectations For", r"Spotlight On",
             r"Understanding .* Performance", r"Market Cap", r"Momentum Score", r"Technical Analysis")
OPTIONS = _rx(r"\boptions?\b", r"\bcall (sweep|buyer)", r"\bput (sweep|buyer)", r"\bwhales?\b")
INSIDER = _rx(r"\binsider\b", r"\bForm 4\b", r"\bexercises?\b.*\boptions\b", r"\b(sells?|buys?|sold|bought) [\$\d.,]+[KMB]? (of|worth)",
              r"\bstake\b", r"\bholdings?\b", r"\b13F\b")
EARN_PREVIEW = _rx(r"\bearnings preview\b", r"\bahead of (Q[1-4]|earnings)", r"\bto report\b", r"\bon deck\b", r"\bexpectations\b")

CHAN = {
    "analyst ratings": "analyst_rating", "price target": "analyst_rating", "upgrades": "analyst_rating",
    "downgrades": "analyst_rating", "initiation": "analyst_rating", "reiteration": "analyst_rating",
    "earnings": "earnings_guidance", "guidance": "earnings_guidance", "earnings beats": "earnings_guidance",
    "earnings misses": "earnings_guidance",
    "fda": "regulatory_approval", "m&a": "m_and_a", "legal": "legal", "dividends": "capital_return_financing",
    "buybacks": "capital_return_financing", "offerings": "capital_return_financing",
    "movers": "market_move", "intraday update": "market_move", "insider trades": "insider_holdings",
    "hedge funds": "insider_holdings", "options": "options_activity", "short sellers": "short_interest",
    "management": "management", "rumors": "rumors",
}
DIGEST_CH = {"broad u.s. equity etfs", "market summary", "pre-market outlook", "econ #s", "economics", "federal reserve",
             "macro economic events", "futures", "commodities", "sector etfs", "eurozone"}


def classify_bz(title, channels, ticker, n_tickers, mention):
    t = title or ""
    ch = [c.lower() for c in (channels or [])]
    if FILLER.search(t):
        return ["auto_filler"]
    if "options" in ch and OPTIONS.search(t):
        return ["options_activity"]
    cats = set(c for c in v1_classify(t, ticker) if c != "other")
    for c in ch:
        k = CHAN.get(c)
        if k and k not in ("options_activity",):
            # channel-derived labels are only trusted for single-name stories (digests carry many channels)
            if n_tickers <= 3 or mention:
                cats.add(k)
    if INSIDER.search(t) and not cats - {"m_and_a", "insider_holdings"}:
        cats.add("insider_holdings")
    if n_tickers >= 4 and not mention:
        cats = {c for c in cats if c in ("macro_sector", "market_move", "analyst_rating", "earnings_guidance")}
        cats.add("multi_stock_digest")
    if not cats and any(c in DIGEST_CH for c in ch):
        cats.add("macro_sector")
    if "earnings_guidance" in cats and EARN_PREVIEW.search(t):
        cats.discard("earnings_guidance"); cats.add("earnings_preview")
    return sorted(cats) or ["other"]
