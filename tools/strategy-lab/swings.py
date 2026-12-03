"""Revamp, 2026-12-02: after a -10% / +10% fortnight that every bot sat out, which rules make money from big two-way
swings? Short-term mean reversion (buy panic, sell the bounce) with and without the 200-day filter, trend + mean
reversion combined, inverse ETFs in downtrends. Same rules as backtest.py: signals at the close, trades at the close
with slippage, 2016-21 in sample, 2022-26 out of sample, +1d = a day late; idle money in BIL. "swing" = Nov 13 - Dec 1,
2026 (QQQ 680 -> 608 -> 670)."""
import warnings
warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
import backtest as b
from creative import band_state, lev_trend
from reassess import hdr
import reassess
from reassess2 import with_bil

reassess.RECENT = "2026-11-13"
COST = {"QQQ": 5, "SPY": 5, "TQQQ": 10, "UPRO": 10, "PSQ": 5, "SQQQ": 10, "SH": 5, "BIL": 2}


def show(name, f):
    w, px, cost = with_bil(f)
    r, _ = b.run(w, px, cost)
    late, _ = b.run(w, px, cost, 1)
    held = (w.drop(columns=["BIL"]).sum(axis=1) > 0.01)
    trades = (held.astype(int).diff().abs() > 0).sum() / 2 / (len(held) / 252)
    i, o, l = b.stats(r[:b.SPLIT], 252), b.stats(r[b.SPLIT:], 252), b.stats(late[b.SPLIT:], 252)
    sw = (1 + r[reassess.RECENT:]).prod() - 1
    print(f"{name:48} {i['cagr']:7.1%} {o['cagr']:7.1%} {l['cagr']:7.1%} {o['sharpe']:6.2f} {o['maxdd']:7.1%} "
          f"{sw:7.1%} {held.mean():5.0%} {trades:5.0f}")


def head(t):
    print(f"\n{t}\n{'strategy':48} {'16-21':>7} {'22-26':>7} {'+1d':>7} {'Sharpe':>6} {'MaxDD':>7} {'swing':>7} "
          f"{'inmkt':>5} {'tr/y':>5}")


def mean_rev(sig="QQQ", hold="QQQ", rsi_max=10, trend=None, vix_min=None, exit_="sma5", max_days=10):
    """Buy `hold` at the close when the signal's RSI(2) < rsi_max (trend: 'up' = only above the 200-day average,
    None = any time; vix_min: only when the VIX is at least that); sell when the close is above its 5-day average
    (exit_='sma5') or after max_days."""
    px = b.closes(sorted({sig, hold}))
    c = px[sig]
    r2, s5, s200 = b.rsi(c, 2), c.rolling(5).mean(), c.rolling(200).mean()
    vix = b.closes(["VIX"])["VIX"].reindex(px.index).ffill()
    w = pd.DataFrame(0.0, index=px.index, columns=px.columns)
    inpos, days = False, 0
    for i, d in enumerate(px.index):
        if np.isnan(s200.iloc[i]):
            continue
        if inpos:
            days += 1
            if c.iloc[i] > s5.iloc[i] or days >= max_days:
                inpos = False
        elif r2.iloc[i] < rsi_max and (trend != "up" or c.iloc[i] > s200.iloc[i]) \
                and (vix_min is None or vix.iloc[i] >= vix_min):
            inpos, days = True, 0
        if inpos:
            w.loc[d, hold] = 1.0
    return w, px, COST


def drop_buy(sig="QQQ", hold="QQQ", drop=-0.03, max_days=5):
    """Buy at the close of a day the signal fell more than `drop`; sell when the close is above the 5-day average
    or after max_days."""
    px = b.closes(sorted({sig, hold}))
    c = px[sig]
    ret, s5 = c.pct_change(), c.rolling(5).mean()
    w = pd.DataFrame(0.0, index=px.index, columns=px.columns)
    inpos, days = False, 0
    for i, d in enumerate(px.index):
        if inpos:
            days += 1
            if c.iloc[i] > s5.iloc[i] or days >= max_days:
                inpos = False
        elif ret.iloc[i] < drop:
            inpos, days = True, 0
        if inpos:
            w.loc[d, hold] = 1.0
    return w, px, COST


def trend_plus_mr(lev="TQQQ", mr_hold="TQQQ", rsi_max=5):
    """Trend ON (QQQ 200-day, 2% band): hold `lev`. Trend OFF: buy `mr_hold` on RSI(2) < rsi_max dips and sell the
    bounce (close above the 5-day average, at most 10 days); otherwise BIL."""
    px = b.closes(sorted({"QQQ", lev, mr_hold}))
    c = px["QQQ"]
    on = band_state(c)
    r2, s5 = b.rsi(c, 2), c.rolling(5).mean()
    w = pd.DataFrame(0.0, index=px.index, columns=px.columns)
    inpos, days = False, 0
    for i, d in enumerate(px.index):
        if on.iloc[i]:
            inpos = False
            w.loc[d, lev] = 1.0
            continue
        if inpos:
            days += 1
            if c.iloc[i] > s5.iloc[i] or days >= 10:
                inpos = False
        elif r2.iloc[i] < rsi_max:
            inpos, days = True, 0
        if inpos:
            w.loc[d, mr_hold] = 1.0
    return w, px, COST


def trend_both_ways(long="TQQQ", short="PSQ"):
    """Trend ON: `long`; trend OFF: an inverse fund (a cash account cannot short, but it can buy PSQ/SQQQ)."""
    px = b.closes(sorted({"QQQ", long, short}))
    on = band_state(px["QQQ"])
    w = pd.DataFrame(0.0, index=px.index, columns=px.columns)
    w.loc[on, long] = 1.0
    w.loc[~on & px["QQQ"].rolling(200).mean().notna(), short] = 1.0
    return w, px, COST


if __name__ == "__main__":
    head("References")
    show("Trend Rider now (QQQ trend -> TQQQ)", lev_trend("QQQ", "TQQQ")()[:3])
    show("QQQ buy & hold", b.buy_hold("QQQ")()[:3])
    head("1. Mean reversion: buy panic, sell the bounce (close > 5-day avg)")
    for hold in ("QQQ", "TQQQ"):
        show(f"  {hold}, RSI2<10, only above 200d (Dip Sniper-like)", mean_rev(hold=hold, rsi_max=10, trend="up"))
        show(f"  {hold}, RSI2<10, any trend", mean_rev(hold=hold, rsi_max=10))
        show(f"  {hold}, RSI2<5, any trend", mean_rev(hold=hold, rsi_max=5))
        show(f"  {hold}, RSI2<10, any trend, VIX>=25", mean_rev(hold=hold, rsi_max=10, vix_min=25))
    show("  SPY->UPRO, RSI2<10, any trend", mean_rev("SPY", "UPRO", 10))
    show("  SPY->UPRO, RSI2<5, any trend", mean_rev("SPY", "UPRO", 5))
    head("2. Buy a big down day")
    for dd in (-0.02, -0.03, -0.04):
        show(f"  QQQ fell more than {-dd:.0%}: buy TQQQ", drop_buy(hold="TQQQ", drop=dd))
    head("3. Trend + mean reversion in one bot")
    show("  TQQQ in uptrends; TQQQ dips (RSI2<5) in downtrends", trend_plus_mr("TQQQ", "TQQQ", 5))
    show("  TQQQ in uptrends; TQQQ dips (RSI2<10) in downtrends", trend_plus_mr("TQQQ", "TQQQ", 10))
    show("  TQQQ in uptrends; QQQ dips (RSI2<10) in downtrends", trend_plus_mr("TQQQ", "QQQ", 10))
    head("4. Inverse funds in downtrends")
    show("  TQQQ up / PSQ (1x inverse) down", trend_both_ways("TQQQ", "PSQ"))
    show("  TQQQ up / SQQQ (3x inverse) down", trend_both_ways("TQQQ", "SQQQ"))
