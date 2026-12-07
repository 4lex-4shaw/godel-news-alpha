"""Idiosyncratic (abnormal) 1-minute returns.

For benchmark B in {index ETF (SPY/QQQ), peer universe}:
  r_t(stock) = alpha + beta * r_t(B) + e_t, beta estimated on the prior 20 trading days of
  regular-session minutes (OLS, Dimson lag terms optional for thin names).
  abnormal_t = r_t(stock) - beta * r_t(B);   CAR(a,b) = sum of abnormal over minutes a..b.
Two separate series are kept: ar_index and ar_universe.
"""
import numpy as np, pandas as pd


def rolling_beta(stock: pd.Series, bench: pd.Series, window_minutes: int = 20 * 390) -> pd.Series:
    cov = stock.rolling(window_minutes, min_periods=window_minutes // 2).cov(bench)
    var = bench.rolling(window_minutes, min_periods=window_minutes // 2).var()
    return (cov / var).shift(1)  # only past data


def abnormal_returns(stock: pd.Series, bench: pd.Series, beta: pd.Series) -> pd.Series:
    return stock - beta * bench
