# All-US-stocks 1-second bars (Massive Starter, REST)

- Universe: every ticker in the SIP day-aggregate flat files 2021-12-09..2026-12-07 whose reference type is CS, ADRC, ETF, ETS, ETV or ETN
  (active + delisted), plus 137 renamed/old symbols (FB-style) not in the reference list; test symbols excluded.
  16,181 tickers, 11,992,755 ticker-days (only days each ticker actually traded).
- Tiers: 1 = current S&P 500 (+ old symbols of members, SPY/QQQ/IWM/DIA), 2 = Nasdaq-100 not in tier 1,
  3 = next 1,000 stocks + 300 ETPs by 5-year dollar volume, 4 = the rest by dollar volume. Dec 2021 goes first for every ticker
  because the plan's 5-year window rolls forward one day per day.
- Flat files: no second_aggs prefix exists; trades_v1/quotes_v1 are listed but GET returns 403 on Starter.
- Output on the PC: D:\massive-seconds-all\bars\<YYYY>\<TICKER>_<YYYY>.csv.gz (one bundle per ticker-year, rows ticker,t,o,h,l,c,v,vw,n),
  manifest.csv, COMPLETE.txt; logs\progress.json. Synced to Drive by MarketDataDriveSync (gdrive:market-data/seconds-all).
- Code: src/massive_allsec_downloader.py, src/massive_allsec_setup_windows.ps1; task list built from data/reference/allsec (not committed).
