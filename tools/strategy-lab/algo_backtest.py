"""Backtests of the live algorithms themselves: tools/claude-trader/algos.py, the code the trader runs, walked over
ten years of daily closes. Each day the strategy sees indicators computed from closes up to that day (as the app
computes them) and decides at the close; idle money sits in BIL. Same costs and splits as backtest.py.
Run: PYTHONPATH=site:. python algo_backtest.py"""
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "claude-trader"))
import numpy as np
import pandas as pd
import algos
import backtest as b
import reassess

reassess.RECENT = "2026-11-13"
LEAGUE_START = "2026-10-15"


def closes(syms, crypto=False):
    """Adjusted closes on stock trading days (crypto: every day), forward-filled; NaN before a symbol listed."""
    px = pd.concat({s.replace("/USD", ""): b.load(s.replace("/USD", ""))["adjclose"] for s in syms}, axis=1)
    if not crypto:
        px = px.reindex(b.load("SPY").index)
    return px.ffill()


def walk(strategy, seed="bot", start="2016-11-01"):
    crypto = strategy.crypto
    trade_syms = set(strategy.symbols())
    need = strategy.needs()
    px = closes(sorted(trade_syms | set(need) | {"BIL"}), crypto)
    if crypto:
        bil = b.load("BIL")["adjclose"].reindex(px.index).ffill()
        px["BIL"] = bil
    ends = b.month_ends(px.index)
    hist = {s: px[s.replace("/USD", "")].to_numpy() for s in need}
    rows, state, held = [], {}, {}
    for k, d in enumerate(px.index):
        if d < pd.Timestamp(start):
            continue
        ind = {}
        for s in need:
            c = hist[s][max(0, k - 299):k + 1]
            c = c[~np.isnan(c)].tolist()
            if len(c) >= 210:                # a symbol too new to have history is left out, as in the live app
                ind[s] = algos.indicators(c)
        try:
            dec = strategy.decide(algos.Ctx(ind, dict(held), d in ends, state, d.strftime("%Y-%m-%d"), seed))
        except KeyError:                     # a signal the strategy needs has no history yet
            rows.append((d, dict(held)))
            continue
        if dec.targets is not None:
            held = {k.replace("/USD", ""): v for k, v in dec.targets.items() if v > 0}
        rows.append((d, dict(held)))
    cols = sorted({k for _, h in rows for k in h} | {"BIL"})
    w = pd.DataFrame([{c: h.get(c, 0.0) for c in cols} for _, h in rows], index=[d for d, _ in rows])
    w["BIL"] = (1 - w.drop(columns=["BIL"]).sum(axis=1)).clip(lower=0)
    pxw = px[[c for c in cols if c in px.columns]].reindex(w.index)
    cost = {c: (10 if c in ("TQQQ", "SOXL", "UPRO", "TECL") or "/" in c or c in ("BTC", "ETH") else 2 if c == "BIL"
                else 5) for c in cols}
    r, _ = b.run(w, pxw.ffill(), cost)
    late, _ = b.run(w, pxw.ffill(), cost, 1)
    return r, late, w


def show(name, strategy, seed="bot"):
    r, late, w = walk(strategy, seed)
    per = 365 if strategy.crypto else 252
    i, o, l = b.stats(r[:b.SPLIT], per), b.stats(r[b.SPLIT:], per), b.stats(late[b.SPLIT:], per)
    inmkt = (w.drop(columns=["BIL"]).sum(axis=1) > 0.01).mean()
    sw = (1 + r[reassess.RECENT:]).prod() - 1
    lg = (1 + r[LEAGUE_START:]).prod() - 1
    print(f"{name:40} {i.get('cagr', np.nan):7.1%} {o['cagr']:7.1%} {l['cagr']:7.1%} {o['sharpe']:6.2f} "
          f"{o['maxdd']:7.1%} {sw:7.1%} {lg:7.1%} {inmkt:5.0%}")


if __name__ == "__main__":
    print(f"{'algorithm (algos.py)':40} {'16-21':>7} {'22-26':>7} {'+1d':>7} {'Sharpe':>6} {'MaxDD':>7} "
          f"{'swing':>7} {'league':>7} {'inmkt':>5}")
    show("trend QQQ->TQQQ (Trend Rider)", algos.Trend(signal="QQQ", hold="TQQQ"))
    show("panic QQQ->TQQQ rsi<5 (Panic Buyer)", algos.Panic(hold="TQQQ", rsi_max=5))
    show("panic QQQ->QQQ rsi<5 (Panic Lite)", algos.Panic(hold="QQQ", rsi_max=5))
    show("trend_panic TQQQ (Trend + Panic)", algos.TrendPanic(lev="TQQQ", mr_hold="TQQQ", rsi_max=5))
    show("scared SPY 50% (Scaredy Cat)", algos.Scared(hold="SPY", size=0.5))
    show("scared SPY 100%", algos.Scared(hold="SPY", size=1.0))
    show("momentum top1 (Momentum Junkie)", algos.Momentum())
    show("momentum top2", algos.Momentum(top=2))
    for seed in ("dart_a", "dart_b", "dart_c"):
        show(f"dart 5 random ({seed})", algos.Dart(), seed)
    show("rotation Safe Haven", algos.Rotation(universe="GLD,TLT,UUP,DBC", safe="SHY", top=1))
    show("rotation Sectors top3", algos.Rotation(universe="XLK,XLF,XLE,XLV,XLY,XLP,XLI,XLU,XLB,XLRE,SMH,QQQ,GLD,TLT",
                                                 safe="SHY", top=3))
    show("crypto_stack BTC/ETH", algos.CryptoStack())
