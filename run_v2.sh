#!/usr/bin/env bash
# Study v2 pipeline. Every step is resumable / cached under data/derived/v2 (gitignored). Keys come from
# /home/box/secrets/massive.env and are never printed.
set -e
python3 src/benzinga_news_downloader.py tickers --root data/raw/benzinga_news --state-dir data/state --env-file /home/box/secrets/massive.env --cutoff 2026-12-08
python3 -m src.edgar_headlines                                      # EX-99 headlines for target 8-K/6-K
python3 -m src.prices --start 2021-11-01 --end 2026-12-07 --workers 8 --procs   # SIP minute flat files (study tickers)
python3 -m src.v2_universe                                          # 5-year 1m-correlation universes
python3 -m src.v2_news                                              # Benzinga + EDGAR + Godel stories, classified
python3 -m src.v2_events                                            # event/baseline seconds -> price queries
# PC: python seconds_sample_pc.py seconds_queries_pc.csv.gz seconds_samples_pc.csv.gz  (D:\massive-seconds), copy back to data/derived/v2/
python3 -m src.seconds_rest SPY,QQQ,EWN,XLV,SMH,CRM,ADSK,PYPL,TWLO,CRWD,ADBE,ABT,ZTS,NVDA,ADI
python3 -m src.seconds_rest SQ 2021-12-09 2025-01-20
python3 -m src.v2_study results/2026-12-08                          # per-target checkpoints in data/derived/v2/stage_*.pkl
python3 -m src.v2_report results/2026-12-08
# v3 intraday deep dive
python3 -m src.v3_retime && python3 -m src.v3_events
# PC: python seconds_sample_pc.py v3_queries_pc.csv.gz v3_samples_pc.csv.gz ; copy to data/derived/v3/samples_pc.csv.gz
python3 -m src.v3_study results/2026-12-08                          # per-target checkpoints data/derived/v3/ar_*.parquet
