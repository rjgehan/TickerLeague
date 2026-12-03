"""Coded trading strategies for the claude-trader's algorithm engine (standard library only).

A bot whose strategy (on its page in the app) starts with "ALGO <name>" is traded by code instead of Claude, e.g.
    ALGO panic hold=TQQQ rsi_max=5
Each strategy is a pure function of the day's indicators, what the bot holds and its own small state: it returns
target weights (fractions of the account value; whatever is left over sits in BIL). The same functions run live
(fed by the app's /assets/{symbol}/indicators) and in the backtests (tools/strategy-lab/algo_backtest.py, fed by
indicators computed here from daily closes the same way the app computes them), so what trades is what was tested.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

PARK = "BIL"   # idle money (T-bills); never a signal


# ------------------------------------------------------------------------------------------------ indicators

def sma(c: list, n: int):
    return sum(c[-n:]) / n if len(c) >= n and n > 0 else None


def rsi(c: list, n: int):
    """Wilder RSI over the whole list, seeded with the first change (as the app's Indicators.rsi)."""
    if len(c) < n + 1:
        return None
    gain = loss = 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        g, l = max(d, 0.0), max(-d, 0.0)
        if i == 1:
            gain, loss = g, l
        else:
            gain = (gain * (n - 1) + g) / n
            loss = (loss * (n - 1) + l) / n
    return 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)


def indicators(closes: list) -> dict:
    """The fields of GET /assets/{symbol}/indicators that the strategies use, from daily closes (oldest first, the
    last one today's). The app computes them over its last 300 closes."""
    c = closes[-300:]
    price = c[-1]
    s200, s50 = sma(c, 200), sma(c, 50)
    return {
        "price": price, "sma5": sma(c, 5), "sma50": s50, "sma200": s200,
        "vsSma200": price / s200 - 1 if s200 else None, "vsSma50": price / s50 - 1 if s50 else None,
        "rsi2": rsi(c, 2), "return21": price / c[-22] - 1 if len(c) >= 22 else None,
        "return63": price / c[-64] - 1 if len(c) >= 64 else None,
        "return126": price / c[-127] - 1 if len(c) >= 127 else None,
    }


def num(x):
    """A number from the app's JSON (prices and ratios arrive as strings)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


# ------------------------------------------------------------------------------------------------ strategies

@dataclass
class Ctx:
    """What a strategy sees at one decision: indicators by symbol, the weights held now (BIL excluded), whether
    today is the month's last trading day, and its own state (a small dict kept between decisions)."""
    ind: dict
    held: dict
    month_end: bool = False
    state: dict = field(default_factory=dict)
    date: str = ""            # the trading date, YYYY-MM-DD (ET)
    seed: str = ""            # the bot's handle: random choices differ per bot


@dataclass
class Decision:
    targets: dict | None      # symbol -> weight of the account value (missing = 0, the rest goes to BIL);
    #                           None = keep everything as it is (no trades)
    why: str                  # one line for the journal and the order rationales


class Strategy:
    name = ""
    crypto = False            # decides every day (crypto trades 24/7) instead of on trading days only

    def __init__(self, **params):
        self.params = params

    def symbols(self) -> list:
        raise NotImplementedError

    def needs(self) -> list:
        """The symbols whose indicators the decision reads (most strategies: all of symbols())."""
        return self.symbols()

    def decide(self, ctx: Ctx) -> Decision:
        raise NotImplementedError


def band(state: dict, key: str, vs200, enter=0.02, leave=-0.02) -> bool:
    """The 200-day trend switch with a 2% band, kept in state: ON once vs200 > enter, OFF once < leave; the first
    reading starts it ON if the price is above its average."""
    on = state.get(key)
    if vs200 is None:
        return bool(on)
    if on is None:
        on = vs200 > 0
    elif not on and vs200 > enter:
        on = True
    elif on and vs200 < leave:
        on = False
    state[key] = on
    return on


class Trend(Strategy):
    """Hold `hold` while `signal` trends up (200-day average, 2% band); otherwise BIL. Trend Rider: QQQ -> TQQQ."""
    name = "trend"

    def symbols(self):
        return [self.params.get("signal", "QQQ"), self.params.get("hold", "TQQQ")]

    def needs(self):
        return self.symbols()[:1]

    def decide(self, ctx):
        sig, hold = self.symbols()
        i = ctx.ind[sig]
        on = band(ctx.state, "on", i["vsSma200"])
        return Decision({hold: 1.0} if on else {}, f"{sig} vsSma200 {i['vsSma200']:+.2%}: trend {'ON' if on else 'OFF'}")


class Panic(Strategy):
    """Buy panic, sell the bounce: buy `hold` at the close when `signal`'s RSI(2) < rsi_max (any trend); sell when
    the close is above its 5-day average or after max_days decisions. Backtest (TQQQ, RSI2<5): 2022-26 32.5%/yr,
    worst drop -18.5%, but 5.5%/yr in 2016-21 and much less a day late: it must trade at the close."""
    name = "panic"

    def symbols(self):
        return [self.params.get("signal", "QQQ"), self.params.get("hold", "TQQQ")]

    def needs(self):
        return self.symbols()[:1]

    def decide(self, ctx):
        sig, hold = self.symbols()
        rsi_max, max_days = float(self.params.get("rsi_max", 5)), int(self.params.get("max_days", 10))
        i = ctx.ind[sig]
        st = ctx.state
        if st.get("in"):
            st["days"] = st.get("days", 0) + 1
            if i["price"] > i["sma5"] or st["days"] >= max_days:
                st["in"] = False
                return Decision({}, f"{sig} {i['price']:.2f} vs sma5 {i['sma5']:.2f}, day {st['days']}: bounce over, out")
            return Decision({hold: 1.0}, f"{sig} {i['price']:.2f} still under sma5 {i['sma5']:.2f}: hold {hold}")
        if i["rsi2"] is not None and i["rsi2"] < rsi_max:
            st.update({"in": True, "days": 0})
            return Decision({hold: 1.0}, f"{sig} rsi2 {i['rsi2']:.1f} < {rsi_max:g}: panic, buy {hold}")
        return Decision({}, f"{sig} rsi2 {i['rsi2']:.1f}: no panic")


class TrendPanic(Strategy):
    """Trend ON: hold `lev`. Trend OFF: the Panic rule in `mr_hold`. Backtest (TQQQ/TQQQ, RSI2<5): 2016-21 33%/yr,
    2022-26 42%/yr, worst drop -42%."""
    name = "trend_panic"

    def symbols(self):
        return ["QQQ", self.params.get("lev", "TQQQ"), self.params.get("mr_hold", "TQQQ")]

    def needs(self):
        return ["QQQ"]

    def decide(self, ctx):
        _, lev, mr = self.symbols()
        i = ctx.ind["QQQ"]
        if band(ctx.state, "on", i["vsSma200"]):
            ctx.state.pop("panic", None)
            return Decision({lev: 1.0}, f"QQQ vsSma200 {i['vsSma200']:+.2%}: trend ON, hold {lev}")
        sub = ctx.state.setdefault("panic", {})
        d = Panic(signal="QQQ", hold=mr, rsi_max=self.params.get("rsi_max", 5)).decide(
            Ctx(ctx.ind, ctx.held, ctx.month_end, sub))
        return Decision(d.targets, f"trend OFF (QQQ vsSma200 {i['vsSma200']:+.2%}); {d.why}")


class Rotation(Strategy):
    """On the month's last trading day: the top `top` of `universe` by 6-month return, each only if it beats `safe`
    (else its share goes to `safe`). Safe Haven: GLD TLT UUP DBC, top 1; Sector Rotation: 14 ETFs, top 3."""
    name = "rotation"

    def symbols(self):
        return self.universe() + [self.params.get("safe", "SHY")]

    def universe(self):
        return [s for s in str(self.params.get("universe", "GLD,TLT,UUP,DBC")).split(",") if s]

    def decide(self, ctx):
        if not ctx.month_end and ctx.state.get("started"):   # the first run rebuilds at once
            return Decision(None, "holds until the month's last session")
        ctx.state["started"] = True
        top, safe = int(self.params.get("top", 1)), self.params.get("safe", "SHY")
        mom = {s: ctx.ind[s]["return126"] for s in self.universe() if ctx.ind[s]["return126"] is not None}
        bar = ctx.ind[safe]["return126"] or 0.0
        picks = sorted(mom, key=mom.get, reverse=True)[:top]
        out = {}
        for s in picks:
            k = s if mom[s] > bar else safe
            out[k] = out.get(k, 0.0) + 1.0 / top
        why = ", ".join(f"{s} {mom[s]:+.1%}" for s in picks) + f" vs {safe} {bar:+.1%}"
        return Decision(out, f"month-end rotation: {why}")


class CryptoStack(Strategy):
    """For each coin: `full` of the account if price > sma50 and sma200, `half` if above sma50 only, else 0."""
    name = "crypto_stack"
    crypto = True

    def symbols(self):
        return [s for s in str(self.params.get("coins", "BTC/USD,ETH/USD")).split(",") if s]

    def decide(self, ctx):
        full, half = float(self.params.get("full", 0.5)), float(self.params.get("half", 0.25))
        out, why = {}, []
        for s in self.symbols():
            i = ctx.ind[s]
            w = full if i["price"] > i["sma50"] and i["price"] > i["sma200"] else half if i["price"] > i["sma50"] else 0.0
            if w:
                out[s] = w
            why.append(f"{s} {w:.0%}")
        return Decision(out, "targets " + ", ".join(why))


class Scared(Strategy):
    """Afraid to buy: `size` of the account in `hold` only while it is above its 50-day average AND more than 2%
    above its 200-day; out at the first close under the 50-day. Everything else in T-bills."""
    name = "scared"

    def symbols(self):
        return [self.params.get("hold", "SPY")]

    def decide(self, ctx):
        hold = self.symbols()[0]
        size = float(self.params.get("size", 0.5))
        i = ctx.ind[hold]
        brave = (i["vsSma50"] or -1) > 0 and (i["vsSma200"] or -1) > (0.02 if not ctx.held else 0)
        return Decision({hold: size} if brave else {},
                        f"{hold} vsSma50 {i['vsSma50']:+.2%}, vsSma200 {i['vsSma200']:+.2%}: "
                        + ("everything agrees, in" if brave else "too scary, out"))


class Momentum(Strategy):
    """Not afraid of risk: on the month's last session, all in the single best 3-month performer of a list of
    high flyers (no trend filter, no stop)."""
    name = "momentum"

    def symbols(self):
        return [s for s in str(self.params.get("universe", "TSLA,NVDA,COIN,PLTR,AMD,MSTR,TQQQ,SOXL")).split(",") if s]

    def decide(self, ctx):
        if not ctx.month_end and ctx.state.get("started"):   # the first run rebuilds at once
            return Decision(None, "rides its pick until the month's last session")
        ctx.state["started"] = True
        top = int(self.params.get("top", 1))
        mom = {s: ctx.ind[s]["return63"] for s in self.symbols()
               if s in ctx.ind and ctx.ind[s].get("return63") is not None}
        picks = sorted(mom, key=mom.get, reverse=True)[:top]
        return Decision({s: 1.0 / top for s in picks},
                        "hottest 3 months: " + ", ".join(f"{s} {mom[s]:+.0%}" for s in picks))


class Dart(Strategy):
    """The monkey with darts: on the month's last session, `n` stocks drawn at random from a list of big names,
    equal weights. The classic control: can anything here beat chance?"""
    name = "dart"
    UNIVERSE = ("AAPL,MSFT,NVDA,AMZN,GOOGL,META,TSLA,AVGO,JPM,LLY,V,XOM,UNH,COST,WMT,NFLX,AMD,KO,PEP,DIS,BA,NKE,"
                "INTC,CSCO,ORCL,CRM,ADBE,MCD,T,PFE")

    def symbols(self):
        return [s for s in str(self.params.get("universe", self.UNIVERSE)).split(",") if s]

    def needs(self):
        return []

    def decide(self, ctx):
        if not ctx.month_end and ctx.state.get("started"):   # the first run rebuilds at once
            return Decision(None, "keeps its darts until the month's last session")
        ctx.state["started"] = True
        import random
        n = int(self.params.get("n", 5))
        picks = random.Random(f"{ctx.seed}-{ctx.date[:7]}").sample(self.symbols(), n)
        return Decision({s: 1.0 / n for s in picks}, "darts hit " + ", ".join(picks))


STRATEGIES = {c.name: c for c in (Trend, Panic, TrendPanic, Rotation, CryptoStack, Scared, Momentum, Dart)}
ALGO_RE = re.compile(r"^\s*ALGO\s+([a-z_]+)((?:\s+[a-z_]+=[A-Za-z0-9_./,+-]+)*)\s*$", re.M)


def parse(strategy_text: str):
    """The strategy a bot's text names on an "ALGO <name> key=value ..." line, or None for a Claude-run bot.
    Raises ValueError for an unknown strategy name."""
    m = ALGO_RE.search(strategy_text or "")
    if not m or not (strategy_text or "").lstrip().startswith("ALGO"):
        return None
    name = m.group(1)
    if name not in STRATEGIES:
        raise ValueError(f"unknown algorithm {name!r} (known: {', '.join(sorted(STRATEGIES))})")
    params = dict(kv.split("=", 1) for kv in m.group(2).split())
    return STRATEGIES[name](**params)
