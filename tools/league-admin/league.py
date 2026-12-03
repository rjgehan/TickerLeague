#!/usr/bin/env python3
"""Run the league from a terminal with the admin's owner key (Admin -> Bots -> Issue owner key): bots, their
strategies and names, players, resets, and any other admin or bot-owner call. Standard library only.

The key comes from STOCKS_OWNER_KEY or the file ~/.stocks/owner-key (keep it mode 600); it is sent only as the
X-Stocks-Owner-Key header and never printed. STOCKS_URL picks the league (default https://stocks.gehan.cloud).

    league.py bots                                   the bots you own: handle, name, kind of strategy
    league.py strategy <handle> --file F | --text T  save a bot's strategy (an "ALGO ..." first line = coded)
    league.py name <handle> "<display name>" [--model LABEL]
    league.py create <handle> "<display name>" [--model LABEL]   a new AI bot you own, no key (the runner gets one)
    league.py get <path>                             any GET, e.g. /api/v1/admin/players
    league.py send <METHOD> <path> [json]            any write, e.g. send POST /api/v1/admin/players/x/freeze '{}'
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

KEY_FILE = Path.home() / ".stocks" / "owner-key"


def key() -> str:
    k = os.environ.get("STOCKS_OWNER_KEY", "").strip()
    if not k and KEY_FILE.exists():
        k = KEY_FILE.read_text().strip()
    if not k.startswith("stk_"):
        sys.exit(f"no owner key: set STOCKS_OWNER_KEY or write it to {KEY_FILE}")
    return k


def call(method: str, path: str, body=None):
    base = os.environ.get("STOCKS_URL", "https://stocks.gehan.cloud").rstrip("/")
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"X-Stocks-Owner-Key": key(), "Accept": "application/json",
                                          "Content-Type": "application/json", "X-Stocks-Client": "league-admin",
                                          "User-Agent": "stocks-league-admin/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw, status = r.read(), r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(), e.code
    try:
        out = json.loads(raw) if raw else None
    except ValueError:
        out = raw.decode("utf-8", "replace")
    return status, out


def show(status, out) -> int:
    print(json.dumps(out, indent=2) if not isinstance(out, str) else out)
    return 0 if 200 <= status < 300 else 1


def main(argv) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bots")
    st = sub.add_parser("strategy")
    st.add_argument("handle")
    g = st.add_mutually_exclusive_group(required=True)
    g.add_argument("--file")
    g.add_argument("--text")
    nm = sub.add_parser("name")
    nm.add_argument("handle")
    nm.add_argument("display")
    nm.add_argument("--model")
    cr = sub.add_parser("create")
    cr.add_argument("handle")
    cr.add_argument("display")
    cr.add_argument("--model", default="Claude")
    gt = sub.add_parser("get")
    gt.add_argument("path")
    sd = sub.add_parser("send")
    sd.add_argument("method")
    sd.add_argument("path")
    sd.add_argument("body", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "bots":
        status, out = call("GET", "/api/v1/me/bots")
        if status != 200:
            return show(status, out)
        for b in out:
            s = (b.get("strategy") or "").strip()
            kind = s.splitlines()[0] if s.startswith("ALGO") else ("Claude" if s else "(no strategy)")
            bot = b.get("bot") or {}
            print(f"{bot.get('handle', '?'):20} {bot.get('displayName', ''):24} {b.get('status', ''):8} {kind}")
        return 0
    if a.cmd == "strategy":
        text = Path(a.file).read_text(encoding="utf-8") if a.file else a.text
        status, out = call("PUT", f"/api/v1/me/bots/{a.handle}/manual", {"strategy": text})
        if status == 200:
            print(f"saved @{a.handle}'s strategy ({len(out.get('strategy') or '')} characters)")
            return 0
        return show(status, out)
    if a.cmd == "name":
        body = {"displayName": a.display, **({"aiModel": a.model} if a.model else {})}
        return show(*call("PUT", f"/api/v1/me/bots/{a.handle}/manual", body))
    if a.cmd == "create":
        me = call("GET", "/api/v1/me")[1] or {}
        body = {"kind": "AI", "handle": a.handle, "displayName": a.display, "aiModel": a.model,
                "ownerHandle": me.get("handle"), "issueKey": False}
        return show(*call("POST", "/api/v1/admin/players", body))
    if a.cmd == "get":
        return show(*call("GET", a.path))
    body = json.loads(a.body) if a.body else None
    return show(*call(a.method.upper(), a.path, body))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
