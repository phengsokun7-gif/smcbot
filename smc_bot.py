#!/usr/bin/env python3
"""
SMC Signal Bot — វិភាគ Smart Money Concept + Indicator លើមាស (XAUUSD)
ហើយផ្ញើ signal ទៅ Telegram ដោយស្វ័យប្រវត្តិ។

ប្រភពទិន្នន័យ (SOURCE):
  twelvedata  -> តម្លៃ XAU/USD តាម API (ត្រូវការ API key ឥតគិតថ្លៃពី twelvedata.com)
  mt5         -> ទាញពី MetaTrader 5 ផ្ទាល់ពី broker របស់អ្នក (Windows + pip install MetaTrader5)

ដំឡើង:   pip install requests            (បន្ថែម MetaTrader5 បើប្រើ mt5)
សាកល្បង:  python smc_bot.py --demo        (ទិន្នន័យ random, មិនផ្ញើ Telegram)
រត់ពិត:   python smc_bot.py

ការកំណត់ (environment variables):
  SOURCE, SYMBOL, TF, TD_API_KEY, TG_TOKEN, TG_CHAT_ID, POLL_SECONDS

⚠️ មិនមែនជាយោបល់វិនិយោគទេ។ សាកល្បងលើ demo account មុន ហើយប្រើ Stop Loss ជានិច្ច។
"""
import os
import sys
import json
import time
import random
import argparse
import datetime as dt

import requests

SOURCE = os.getenv("SOURCE", "twelvedata")
SYMBOL = os.getenv("SYMBOL", "XAU/USD" if SOURCE == "twelvedata" else "XAUUSD")
TF = os.getenv("TF", "M15")  # M1 M5 M15 M30 H1 H4 D1
TD_API_KEY = os.getenv("TD_API_KEY", "57a84b9272a14b7cae4455ada145c467")
TG_TOKEN = os.getenv("TG_TOKEN", "9123294076:AAGiSIyALipW3_EpDaNkDcVudi-Yg8y6D89M")
TG_CHAT_ID = os.getenv("TG_CHAT_ID", "-5407580191")
POLL_SECONDS = int(os.getenv("POLL_SECONDS", "60"))
BARS = 300
PIVOT = 3

TD_INTERVAL = {"M1": "1min", "M5": "5min", "M15": "15min", "M30": "30min",
               "H1": "1h", "H4": "4h", "D1": "1day"}


# ───────────────────────── ទិន្នន័យ ─────────────────────────
def fetch_twelvedata():
    r = requests.get("https://api.twelvedata.com/time_series", params={
        "symbol": SYMBOL, "interval": TD_INTERVAL[TF], "outputsize": BARS,
        "order": "ASC", "apikey": TD_API_KEY}, timeout=20)
    j = r.json()
    if "values" not in j:
        raise RuntimeError(f"TwelveData error: {j}")
    return [dict(t=v["datetime"], o=float(v["open"]), h=float(v["high"]),
                 l=float(v["low"]), c=float(v["close"])) for v in j["values"]]


def fetch_mt5():
    import MetaTrader5 as mt5
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")
    tf = getattr(mt5, f"TIMEFRAME_{TF}")
    rates = mt5.copy_rates_from_pos(SYMBOL, tf, 0, BARS)
    if rates is None:
        raise RuntimeError(f"MT5 no data for {SYMBOL}")
    return [dict(t=dt.datetime.utcfromtimestamp(int(x["time"])).strftime("%Y-%m-%d %H:%M"),
                 o=float(x["open"]), h=float(x["high"]), l=float(x["low"]),
                 c=float(x["close"])) for x in rates]


def demo_data(n=200, base=2650.0):
    rnd = random.Random()
    p, tr, out = 100.0, 1, []
    for i in range(n):
        if i % 28 == 0:
            tr = rnd.choice([1, -1])
        o = p
        c = o + tr * 0.3 + (rnd.random() - 0.5) * 2.2
        h = max(o, c) + rnd.random() * 0.9
        l = min(o, c) - rnd.random() * 0.9
        out.append(dict(t=f"demo-{i}", o=o, h=h, l=l, c=c))
        p = c
    k = base / 100
    return [dict(t=d["t"], o=d["o"] * k, h=d["h"] * k, l=d["l"] * k, c=d["c"] * k) for d in out]


def get_candles():
    d = fetch_mt5() if SOURCE == "mt5" else fetch_twelvedata()
    return d[:-1]  # បោះ candle ដែលកំពុងបង្កើត (ជៀសវាង repaint)


# ───────────────────────── Indicator ─────────────────────────
def ema(a, n):
    k, e, out = 2 / (n + 1), a[0], []
    for i, v in enumerate(a):
        e = v if i == 0 else v * k + e * (1 - k)
        out.append(e)
    return out


def rsi(c, n=14):
    out = [50.0] * len(c)
    g = l = 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        G, L = max(d, 0), max(-d, 0)
        if i <= n:
            g += G
            l += L
            if i == n:
                g /= n
                l /= n
                out[i] = 100 - 100 / (1 + g / (l or 1e-9))
        else:
            g = (g * (n - 1) + G) / n
            l = (l * (n - 1) + L) / n
            out[i] = 100 - 100 / (1 + g / (l or 1e-9))
    return out


def atr(D, n=14):
    s = 0.0
    for i in range(len(D) - n, len(D)):
        s += max(D[i]["h"] - D[i]["l"], abs(D[i]["h"] - D[i - 1]["c"]),
                 abs(D[i]["l"] - D[i - 1]["c"]))
    return s / n


# ───────────────────────── Smart Money Concept ─────────────────────────
def analyze(D):
    n = len(D)
    cl = [d["c"] for d in D]
    price = cl[-1]
    e20, e50, R = ema(cl, 20), ema(cl, 50), rsi(cl)
    macd = [a - b for a, b in zip(ema(cl, 12), ema(cl, 26))]
    hist = macd[-1] - ema(macd, 9)[-1]
    A = atr(D)

    sh = sl = None
    trend, events, obs, swings = 0, [], [], []
    for i in range(n):
        j = i - PIVOT
        if j >= PIVOT:
            is_h = all(D[k]["h"] <= D[j]["h"] for k in range(j - PIVOT, j + PIVOT + 1) if k != j)
            is_l = all(D[k]["l"] >= D[j]["l"] for k in range(j - PIVOT, j + PIVOT + 1) if k != j)
            if is_h:
                sh = dict(i=j, p=D[j]["h"], b=False)
                swings.append(("H", j, D[j]["h"]))
            if is_l:
                sl = dict(i=j, p=D[j]["l"], b=False)
                swings.append(("L", j, D[j]["l"]))
        if sh and not sh["b"] and D[i]["c"] > sh["p"]:
            sh["b"] = True
            events.append(dict(i=i, p=sh["p"], d=1, t="CHoCH" if trend < 0 else "BOS"))
            trend = 1
            for k in range(i - 1, max(-1, i - 21), -1):
                if D[k]["c"] < D[k]["o"]:
                    obs.append(dict(i=k, d=1, lo=D[k]["l"], hi=D[k]["h"]))
                    break
        if sl and not sl["b"] and D[i]["c"] < sl["p"]:
            sl["b"] = True
            events.append(dict(i=i, p=sl["p"], d=-1, t="CHoCH" if trend > 0 else "BOS"))
            trend = -1
            for k in range(i - 1, max(-1, i - 21), -1):
                if D[k]["c"] > D[k]["o"]:
                    obs.append(dict(i=k, d=-1, lo=D[k]["l"], hi=D[k]["h"]))
                    break

    def alive_ob(o):
        for k in range(o["i"] + 1, n):
            if o["d"] > 0 and D[k]["c"] < o["lo"]:
                return False
            if o["d"] < 0 and D[k]["c"] > o["hi"]:
                return False
        return True
    obs = [o for o in obs if alive_ob(o)]
    seen, uniq = set(), []
    for o in reversed(obs):  # ដក Order Block ដែលដូចគ្នាចេញ (រក្សាថ្មីបំផុត)
        key = (o["d"], round(o["lo"], 2), round(o["hi"], 2))
        if key not in seen:
            seen.add(key)
            uniq.append(o)
    obs = list(reversed(uniq))[-4:]

    fvgs = []
    for i in range(2, n):
        z = None
        if D[i]["l"] > D[i - 2]["h"]:
            z = dict(i=i, d=1, lo=D[i - 2]["h"], hi=D[i]["l"])
        elif D[i]["h"] < D[i - 2]["l"]:
            z = dict(i=i, d=-1, lo=D[i]["h"], hi=D[i - 2]["l"])
        if z:
            filled = any((z["d"] > 0 and D[k]["l"] < z["lo"]) or
                         (z["d"] < 0 and D[k]["h"] > z["hi"]) for k in range(i + 1, n))
            if not filled:
                fvgs.append(z)
    fvgs = fvgs[-4:]

    sweep = 0
    for t in range(n - 6, n):
        for typ, si, sp in swings:
            if si >= t - 1 or si < t - 40:
                continue
            if typ == "H" and D[t]["h"] > sp and D[t]["c"] < sp:
                sweep = -1
            if typ == "L" and D[t]["l"] < sp and D[t]["c"] > sp:
                sweep = 1

    score, why, tol = 0, [], A * 0.4
    if events:
        e = events[-1]
        score += e["d"] * 2
        why.append(f"រចនាសម្ព័ន្ធ៖ {e['t']} {'ឡើង' if e['d'] > 0 else 'ចុះ'} ត្រង់ {e['p']:.2f}")
    ob_hit = set()
    for o in obs:
        if o["lo"] - tol <= price <= o["hi"] + tol and o["d"] not in ob_hit:
            ob_hit.add(o["d"])  # រាប់ម្តងគត់ក្នុងមួយទិស
            score += o["d"] * 2
            why.append(f"តម្លៃក្នុង {'Bullish' if o['d'] > 0 else 'Bearish'} Order Block ({o['lo']:.2f}–{o['hi']:.2f})")
    for f in fvgs:
        if f["lo"] - tol <= price <= f["hi"] + tol:
            score += f["d"]
            why.append(f"តម្លៃជិត {'Bullish' if f['d'] > 0 else 'Bearish'} FVG")
    if sweep:
        score += sweep * 2
        why.append("Liquidity Sweep ក្រោម Swing Low (ត្រឡប់ឡើង)" if sweep > 0
                   else "Liquidity Sweep លើ Swing High (ត្រឡប់ចុះ)")
    if e20[-1] > e50[-1]:
        score += 1
        why.append("EMA20 > EMA50")
    else:
        score -= 1
        why.append("EMA20 < EMA50")
    if R[-1] < 35:
        score += 1
        why.append(f"RSI {R[-1]:.1f} Oversold")
    elif R[-1] > 65:
        score -= 1
        why.append(f"RSI {R[-1]:.1f} Overbought")
    score += 1 if hist > 0 else -1
    why.append("MACD histogram " + ("វិជ្ជមាន" if hist > 0 else "អវិជ្ជមាន"))

    d = 1 if score >= 4 else -1 if score <= -4 else 0
    res = dict(dir=d, score=score, price=price, why=why, rsi=R[-1], atr=A,
               conf=min(95, round(abs(score) / 9 * 100)), sl=None, tp1=None, tp2=None)
    if d:
        risk = A * 1.5
        for o in obs:
            if o["d"] == d and o["lo"] - tol <= price <= o["hi"] + tol:
                r2 = price - (o["lo"] - A * .2) if d > 0 else (o["hi"] + A * .2) - price
                risk = max(r2, A * 1.0)  # SL យ៉ាងតិច 1 ATR
        res.update(sl=price - d * risk, tp1=price + d * risk * 2, tp2=price + d * risk * 3)
    return res


# ───────────────────────── ជូនដំណឹង ─────────────────────────
def format_msg(s, candle_time):
    side = "🟢 BUY" if s["dir"] > 0 else "🔴 SELL"
    return (f"{side} {SYMBOL} [{TF}]\n"
            f"⏱ {candle_time}\n"
            f"Entry: {s['price']:.2f}\n"
            f"SL: {s['sl']:.2f}\n"
            f"TP1 (1:2): {s['tp1']:.2f}\n"
            f"TP2 (1:3): {s['tp2']:.2f}\n"
            f"ទំនុកចិត្ត: {s['conf']}% (score {s['score']})\n"
            f"RSI {s['rsi']:.1f} | ATR {s['atr']:.2f}\n\n"
            + "\n".join("• " + w for w in s["why"])
            + "\n\n⚠️ មិនមែនជាយោបល់វិនិយោគ")


def send_telegram(text):
    if not TG_TOKEN or not TG_CHAT_ID:
        print("[!] មិនទាន់កំណត់ TG_TOKEN / TG_CHAT_ID — បោះពុម្ពតែលើអេក្រង់\n" + text)
        return
    r = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                      json={"chat_id": TG_CHAT_ID, "text": text}, timeout=15)
    if not r.ok:
        print("[!] Telegram error:", r.text)


def run_once_with_state(path):
    """រត់ម្តងរួចបញ្ចប់ — ចងចាំ candle និង signal ចុងក្រោយក្នុងឯកសារ JSON។"""
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        st = {}
    D = get_candles()
    candle = D[-1]["t"]
    if st.get("candle") == candle:
        print(f"[{candle}] candle នេះវិភាគរួចហើយ — រំលង")
        return
    s = analyze(D)
    print(f"[{candle}] score={s['score']} dir={s['dir']}")
    last_dir = st.get("last_signal", 0)
    if s["dir"] and s["dir"] != last_dir:
        send_telegram(format_msg(s, candle))
        last_dir = s["dir"]
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"candle": candle, "last_signal": last_dir}, f)


# ───────────────────────── Main ─────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="ប្រើទិន្នន័យ random (មិនផ្ញើ Telegram)")
    ap.add_argument("--once", action="store_true", help="វិភាគម្តង ហើយបញ្ចប់")
    ap.add_argument("--test-telegram", action="store_true", help="ផ្ញើសារសាកល្បងទៅ Telegram")
    ap.add_argument("--state", help="ឯកសារ JSON ចងចាំ signal ចុងក្រោយ (សម្រាប់ GitHub Actions)")
    a = ap.parse_args()

    if a.test_telegram:
        send_telegram("✅ SMC Signal Bot ភ្ជាប់ Telegram បានជោគជ័យ")
        return
    if a.demo:
        s = analyze(demo_data())
        print(f"Signal: {['SELL', 'WAIT', 'BUY'][s['dir'] + 1]} | score {s['score']} | "
              f"price {s['price']:.2f} | conf {s['conf']}%")
        print("\n".join("• " + w for w in s["why"]))
        if s["dir"]:
            print(f"SL {s['sl']:.2f} TP1 {s['tp1']:.2f} TP2 {s['tp2']:.2f}")
        return

    if a.state:
        run_once_with_state(a.state)
        return

    print(f"SMC Bot ចាប់ផ្តើម: {SYMBOL} {TF} ពី {SOURCE} (poll {POLL_SECONDS}s)")
    last_candle, last_dir = None, 0
    while True:
        try:
            D = get_candles()
            if D[-1]["t"] != last_candle:  # មាន candle ថ្មីបិទ
                last_candle = D[-1]["t"]
                s = analyze(D)
                print(f"[{last_candle}] score={s['score']} dir={s['dir']}")
                if s["dir"] and s["dir"] != last_dir:
                    send_telegram(format_msg(s, last_candle))
                if s["dir"]:
                    last_dir = s["dir"]
        except Exception as e:
            print("[!] error:", e)
        if a.once:
            break
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
