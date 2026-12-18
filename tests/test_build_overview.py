#!/usr/bin/env python3
"""
test_build_overview.py — Fixture-Tests fuer build_overview_status.py (overview_v1).

Baut tmp-Fixtures (fx/sl/td/site-root): 2 Bots (bot1 voll mit Curve+risk_state,
bot4 "leer": nur balance + leere trades/positions, KEIN risk_state), kleine
shadow-JSONL, rotation_state mit 1 Challenge, spots_all, Mini-catalog.db
(sqlite3, recipes+strategies), Mini risk_guards, pipeline_status.
decay/tca-Subprozess-Funktionen werden monkeypatcht (Fake-Dicts, schreiben
jeweils die Output-Datei — wie der echte Subprozess).

Run:  python3 tests/test_build_overview.py   → alle PASS / exit 1 bei FAIL
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import build_overview_status as m  # noqa: E402

NOW_DT = datetime(2026, 9, 29, 12, 0, 0, tzinfo=timezone.utc)  # Dienstag
NOW = NOW_DT.timestamp()


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_z(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def space_ts(dt):
    """'YYYY-MM-DD HH:MM:SS'-Format (UTC) — alternativ zu ISO toleriert."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _touch(path, age_s):
    mt = NOW - age_s
    os.utime(path, (mt, mt))


# ══════════════════════════════════════════════════════════════════════════════
# Fixture-Builder
# ══════════════════════════════════════════════════════════════════════════════

def make_fixture(base, with_empty_bot=True, feed_age_s=60.0, gates_active=False,
                 host_equity=50000):
    fx = os.path.join(base, "fx")
    sl = os.path.join(base, "sl")
    td = os.path.join(base, "td")
    root = os.path.join(base, "root")
    for d in (os.path.join(fx, "config"), os.path.join(fx, "data", "shadow"),
              os.path.join(fx, "data", "rotation"), os.path.join(fx, "scripts"),
              os.path.join(sl, "data"), os.path.join(td, "stream"),
              os.path.join(root, "api", "data"), os.path.join(root, "api", "overview")):
        os.makedirs(d, exist_ok=True)

    # ── fx/config ──
    registry = {"bots": {
        "bot1": {"account_id": 1, "demo": True, "strategy_id": 724, "role": "pipeline"},
        "bot4": {"account_id": 2, "demo": False, "is_live": True, "strategy_id": 317,
                 "role": "live"},
    },
        # Slot-Host-Konto (LIVE/DEMO-Split): bot1 routet s724 auf das Live-Konto 99
        "accounts": {"99": {"kind": "live", "is_live": True, "bots": ["bot1"]}}}
    _w = lambda p, o: open(p, "w", encoding="utf-8").write(json.dumps(o))
    _w(os.path.join(fx, "config", "deploy_registry.json"), registry)
    # Einzahlungs-Basis (v3, 16.10.2026): absoluter Echtgeld-G/V je Live-Konto
    _w(os.path.join(fx, "config", "live_capital_basis.json"),
       {"asof": "2026-09-29", "accounts": {"99": {"basis_eur": 450.0}}})
    _w(os.path.join(fx, "config", "risk_guards.json"),
       {"defaults": {"l1_alert_pct": 3.0, "l2_block_pct": 5.0},
        "bots": {"bot4": {"max_loss_ref": 1000.0}}})
    _w(os.path.join(fx, "config", "rotation_policy.json"),
       {"policy": {"challenge_days": 14},
        "targets": [
            {"bot": "bot1", "asset_class": "FX", "slot_ids": ["s724", "srot"]},
            {"bot": "bot4", "asset_class": "METAL", "slot_ids": ["s317"]},
        ]})
    with open(os.path.join(fx, "config", "bot1_multi.toml"), "w") as fh:
        fh.write('[[slots]]\nid = "s724"\nstrategy_id = 724\naccount_id = 99\n')

    # ── bot1 (voll) ──
    _w(os.path.join(fx, "data", "bot1_balance.json"),
       {"balance": 98234, "money_digits": 2, "equity": 98510, "account_id": "1",
        "updated": iso_z(NOW_DT - timedelta(minutes=1))})
    # Slot-Host-Konto (kind=live im Registry-Fixture "99") — Echtgeld-KPI (14.10.)
    _w(os.path.join(fx, "data", "account_99_balance.json"),
       {"balance": 50000, "money_digits": 2, "equity": host_equity,
        "updated": iso_z(NOW_DT - timedelta(minutes=1))})
    # Slot-Host-Historie (v4, 16.10.2026) — zweite Kurve in den Kacheln
    _w(os.path.join(fx, "data", "account_99_balance_history.json"),
       {"snapshots": [
           {"timestamp": iso_z(NOW_DT - timedelta(hours=4)), "balance": 495.0},
           {"timestamp": iso_z(NOW_DT - timedelta(hours=3)), "balance": 497.0},
           {"timestamp": iso_z(NOW_DT - timedelta(hours=2)), "balance": 499.0},
           {"timestamp": iso_z(NOW_DT - timedelta(hours=1)), "balance": 500.0},
       ]})
    snaps = []
    eq_vals = [980.0, 981.5, 983.0, 984.5, 985.0]
    for k, eq in enumerate(eq_vals):
        # 900-s-Abstand: Fixture-Zeiten liegen exakt auf dem 15-min-Grid des
        # _align_grid-Rasters (keine Bucket-Kollisionen in der Erwartung (5,5)).
        ts = NOW_DT - timedelta(seconds=3600 - k * 900)
        snaps.append({"timestamp": iso_z(ts), "balance": 982.34,
                      "equity": eq, "open_pnl": 0.0, "positions": 1, "margin": 10.0})
    _w(os.path.join(fx, "data", "bot1_balance_history.json"), {"snapshots": snaps})
    _w(os.path.join(fx, "data", "bot1_risk_state.json"),
       {"bot": "bot1", "equity": 985.1, "dd_pct": -2.0, "level": 0, "block": False,
        "is_live": False, "daily": {"pnl_pct": 0.5},
        "updated": iso_z(NOW_DT - timedelta(minutes=1))})
    _w(os.path.join(fx, "data", "bot1_positions_live.json"),
       [{"position_id": "1", "symbol": "EURUSD", "volume": 100000, "entry": 1.17,
         "sl": 1.16, "side": "buy"},
        {"position_id": "2", "symbol": "XAUUSD", "volume": 100, "entry": 3800.0,
         "sl": 3780.0, "side": "buy"}])
    trades1 = [
        {"closed_at": iso_z(NOW_DT - timedelta(days=2)), "cTrader_profit": 7.5,
         "strategy_id": 724, "symbol": "EURUSD"},
        {"closed_at": iso_z(NOW_DT - timedelta(days=5)), "cTrader_profit": 2.0,
         "strategy_id": 724, "symbol": "EURUSD"},
        {"closed_at": space_ts(NOW_DT - timedelta(days=20)), "pnl": 20.0,
         "strategy_id": 724, "symbol": "XAUUSD"},          # Fallback-Feld + Space-Format
        {"closed_at": iso_z(NOW_DT - timedelta(days=40)), "cTrader_profit": 100.0,
         "strategy_id": 724, "symbol": "EURUSD"},          # außerhalb beider Fenster
    ]
    with open(os.path.join(fx, "data", "bot1_trades.jsonl"), "w") as fh:
        for t in trades1:
            fh.write(json.dumps(t) + "\n")

    # ── bot4 ("leer": balance + leere trades/positions, KEIN risk_state) ──
    if with_empty_bot:
        _w(os.path.join(fx, "data", "bot4_balance.json"),
           {"balance": 50000, "money_digits": 2, "account_id": "2",
            "updated": iso_z(NOW_DT - timedelta(minutes=2))})
        open(os.path.join(fx, "data", "bot4_trades.jsonl"), "w").close()
        with open(os.path.join(fx, "data", "bot4_trades.jsonl"), "a") as fh:
            fh.write(json.dumps({"closed_at": space_ts(NOW_DT - timedelta(days=3)),
                                 "pnl": 12.0, "strategy_id": 317, "symbol": "XAUUSD"}) + "\n")
        _w(os.path.join(fx, "data", "bot4_positions_live.json"), [])

    # ── shadow ──
    shadow_rows = [
        {"strategy_id": 724, "net_pnl": 10.0, "exit_ts": NOW - 2 * 86400,
         "symbol": "EURUSD", "entry_ts": NOW - 2 * 86400 - 60},
        {"strategy_id": 724, "net_pnl": -4.0, "exit_ts": NOW - 10 * 86400,
         "symbol": "EURUSD", "entry_ts": NOW - 10 * 86400 - 60},
        {"strategy_id": 724, "net_pnl": 2.0, "exit_ts": NOW - 20 * 86400,
         "symbol": "XAUUSD", "entry_ts": NOW - 20 * 86400 - 60},
        {"strategy_id": 724, "net_pnl": 4.0, "exit_ts": NOW - 28 * 86400,
         "symbol": "XAUUSD", "entry_ts": NOW - 28 * 86400 - 60},
        {"strategy_id": 724, "net_pnl": -1.0, "exit_ts": NOW - 45 * 86400,
         "symbol": "EURUSD", "entry_ts": NOW - 45 * 86400 - 60},   # > 30d
        {"strategy_id": "724@bot1", "net_pnl": 100.0, "exit_ts": NOW - 3 * 86400,
         "symbol": "EURUSD", "entry_ts": NOW - 3 * 86400 - 60},     # Mirror → skip
        {"strategy_id": 317, "net_pnl": 5.0, "exit_ts": NOW - 2 * 86400,
         "symbol": "XAUUSD", "entry_ts": NOW - 2 * 86400 - 60},
        {"strategy_id": 317, "net_pnl": -2.0, "exit_ts": NOW - 10 * 86400,
         "symbol": "XAUUSD", "entry_ts": NOW - 10 * 86400 - 60},
        {"strategy_id": 317, "net_pnl": 1.0, "exit_ts": NOW - 20 * 86400,
         "symbol": "EURUSD", "entry_ts": NOW - 20 * 86400 - 60},
        {"strategy_id": 317, "net_pnl": 2.0, "exit_ts": NOW - 28 * 86400,
         "symbol": "EURUSD", "entry_ts": NOW - 28 * 86400 - 60},
        {"strategy_id": 999, "net_pnl": 50.0, "exit_ts": NOW - 40 * 86400,
         "symbol": "EURUSD", "entry_ts": NOW - 40 * 86400 - 60},
    ]
    with open(os.path.join(fx, "data", "shadow", "shadow_trades.jsonl"), "w") as fh:
        for r in shadow_rows:
            fh.write(json.dumps(r) + "\n")

    # ── rotation ──
    _w(os.path.join(fx, "data", "rotation", "rotation_state.json"),
       {"slots": {
           "s724": {"holder": 724},
           "srot": {"holder": None,
                    "challenge": {"candidate": 999,
                                  "started": iso_z(NOW_DT - timedelta(days=7))}},
           "s317": {"holder": 317},
       }})

    # ── spots (Feed) ──
    _w(os.path.join(td, "stream", "spots_all.json"),
       {"EURUSD": {"bid": 1.17, "ask": 1.1702, "spread": 0.0002,
                   "timestamp": iso_z(NOW_DT - timedelta(seconds=feed_age_s))},
        "XAUUSD": {"bid": 3800.0, "ask": 3800.4, "spread": 0.4,
                   "timestamp": iso_z(NOW_DT - timedelta(seconds=feed_age_s + 60))}})

    # ── strategy-lab ──
    _w(os.path.join(sl, "data", "worker_status.json"),
       {"status": "recipe_running", "strategy_type": "fx_grid", "elapsed_s": 42,
        "message": "cluster X läuft", "updated_at": iso_z(NOW_DT - timedelta(minutes=1))})
    db_path = os.path.join(sl, "catalog.db")
    if os.path.exists(db_path):
        os.unlink(db_path)
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE strategies (id INTEGER PRIMARY KEY, name TEXT, "
                "wfo_result TEXT, created_at TEXT, status TEXT)")
    con.execute("CREATE TABLE recipes (id INTEGER PRIMARY KEY, status TEXT)")
    con.executemany("INSERT INTO strategies (id, name, wfo_result, created_at, status) "
                    "VALUES (?,?,?,?,?)", [
        (724, "RCP-CLUSTER: fx1_4h_trend_pullback", '{"tier":"B"}',
         space_ts(NOW_DT - timedelta(days=2)), "validated"),
        (317, "RCP-CLUSTER: metal_reversion", '{"tier":"A"}',
         space_ts(NOW_DT - timedelta(days=3)), "validated"),
        (300, "RCP-CLUSTER: old", '{"tier":"C"}',
         space_ts(NOW_DT - timedelta(days=40)), "archived"),
    ])
    con.executemany("INSERT INTO recipes (status) VALUES (?)",
                    [("done",), ("done",), ("queued",), ("running",)])
    con.commit()
    con.close()

    # ── site-root ──
    _w(os.path.join(root, "api", "data", "pipeline_status.json"),
       {"summary": {"total_assets": 10, "ok": 8, "warn": 2, "stale": 0,
                    "generated_at": space_ts(NOW_DT)}})

    # ── Trading-Gates (2026-10-01): release_gate.json + gate_skips.jsonl ──
    _gate_first_off = 20 if gates_active else 90
    _w(os.path.join(td, "release_gate.json"),
       {"built_utc": iso(NOW_DT - timedelta(hours=8)), "horizon_days": 3,
        "pre_min": 30, "rule": "top_releases_pre_window", "n_events": 3,
        "events": [
            {"ts_utc": (NOW_DT + timedelta(minutes=_gate_first_off)).timestamp(),
             "ts_berlin": "29.09. 14:30", "ccy": "USD",
             "title": "Non-Farm Employment Change"},
            {"ts_utc": (NOW_DT + timedelta(hours=26)).timestamp(),
             "ts_berlin": "30.09. 16:00", "ccy": "EUR",
             "title": "ECB Rate Decision"},
            {"ts_utc": (NOW_DT - timedelta(minutes=45)).timestamp(),
             "ts_berlin": "29.09. 11:15", "ccy": "USD", "title": "Altes Event"},
        ]})
    with open(os.path.join(fx, "data", "gate_skips.jsonl"), "w",
              encoding="utf-8") as fh:
        # Chronologisch (append-only-Realität): alt → neu; >7d zählt nicht
        for _age_d, _src, _bot, _sid, _sym in [
                (9, "shadow", None, 1, "XAUUSD"),
                (2, "executor", "bot3", 372, "EURUSD"),
                (1, "shadow", None, 596, "AUDJPY")]:
            fh.write(json.dumps(
                {"ts_utc": iso_z(NOW_DT - timedelta(days=_age_d)),
                 "gate": "release", "source": _src, "bot": _bot, "sid": _sid,
                 "symbol": _sym, "reason": f"Release-Blackout {_sym}"}) + "\n")

    for p in (os.path.join(fx, "data", "bot1_balance.json"),
              os.path.join(fx, "data", "bot1_balance_history.json"),
              os.path.join(fx, "data", "bot1_risk_state.json"),
              os.path.join(fx, "data", "bot1_trades.jsonl"),
              os.path.join(fx, "data", "bot4_balance.json"),
              os.path.join(fx, "data", "bot4_trades.jsonl"),
              os.path.join(fx, "data", "shadow", "shadow_trades.jsonl"),
              os.path.join(fx, "data", "rotation", "rotation_state.json"),
              os.path.join(fx, "config", "deploy_registry.json"),
              os.path.join(fx, "config", "risk_guards.json"),
              os.path.join(fx, "config", "rotation_policy.json"),
              os.path.join(sl, "data", "worker_status.json"),
              os.path.join(root, "api", "data", "pipeline_status.json")):
        if os.path.exists(p):
            _touch(p, 60.0)

    return {"root": root, "fx": fx, "sl": sl, "td": td}


# ══════════════════════════════════════════════════════════════════════════════
# decay/tca-Fakes (monkeypatch; schreiben die Output-Datei wie der echte Lauf)
# ══════════════════════════════════════════════════════════════════════════════

CALLS = {"decay": 0, "tca": 0}


def fake_decay(rows):
    def _run(fx_root, out_path, now_epoch=None):
        CALLS["decay"] += 1
        doc = {"schema": "decay_monitor_v1", "summary": {"total": len(rows)},
               "bots": rows}
        os.makedirs(os.path.dirname(str(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return doc
    return _run


def fake_tca(p90):
    def _run(fx_root, out_path, now_epoch=None):
        CALLS["tca"] += 1
        doc = {"schema": "tca_report_v1",
               "groups": {"overall": {"n": 9, "mean_bps": 0.5, "p90_bps": p90}}}
        os.makedirs(os.path.dirname(str(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return doc
    return _run


def run_build(base, decay_rows=None, tca_p90=1.2, **fixture_kw):
    fx_kw = make_fixture(base, **fixture_kw)
    m.run_decay_monitor = fake_decay(decay_rows if decay_rows is not None
                                     else [{"bot": "bot1", "sid": 724,
                                            "status": "ok", "reasons": []}])
    m.run_tca_report = fake_tca(tca_p90)
    return m.build(fx_kw["root"], fx_kw["fx"], fx_kw["sl"], fx_kw["td"], now=NOW)


# ══════════════════════════════════════════════════════════════════════════════
# Tests (20 asserts)
# ══════════════════════════════════════════════════════════════════════════════

def main():
    base = tempfile.mkdtemp(prefix="ovtest_", dir=HERE)
    failures = []

    def check(name, fn):
        try:
            fn()
            print(f"PASS  {name}")
        except AssertionError as exc:
            failures.append(name)
            print(f"FAIL  {name}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failures.append(name)
            print(f"FAIL  {name}: unexpected {exc.__class__.__name__}: {exc}")

    def t_schema():
        doc = DOCS["base"]
        assert doc["schema"] == "overview_v1" and set(doc.keys()) == {
            "schema", "generated_at_utc", "generated_at_bz", "market_open",
            "gates", "execution_guard", "verdict", "findings", "live", "shadow", "lab", "charts",
            "sources",
        }, f"schema/top-keys falsch: {doc.get('schema')} / {sorted(doc.keys())}"

    def t_fleet():
        fleet = DOCS["base"]["live"]["fleet"]
        assert [b["bot"] for b in fleet] == ["bot1", "bot4"], \
            f"fleet falsch: {[b['bot'] for b in fleet]}"
        assert all(isinstance(b.get("n_7d"), int) and isinstance(b.get("n_30d"), int)
                   for b in fleet), \
            f"n_7d/n_30d fehlen/kein int: {[(b['bot'], b.get('n_7d'), b.get('n_30d')) for b in fleet]}"

    def t_equity():
        b1 = DOCS["base"]["live"]["fleet"][0]
        kpis = DOCS["base"]["live"]["kpis"]
        assert (b1["equity"], b1["balance"], kpis["equity_demo"],
                kpis["equity_live"]) == (985.1, 982.34, 985.1, None), \
            f"equity/balance falsch: {b1['equity']}/{b1['balance']} kpis={kpis['equity_demo']}/{kpis['equity_live']} (risk_state-EUR + money_digits-Skalierung; live-Bot ohne Equity → null statt 0)"

    def t_live_hosts_kpis():
        kpis = DOCS["base"]["live"]["kpis"]
        assert kpis.get("n_live_hosts") == 1 and kpis.get("equity_live_hosts") == 500.0, \
            f"Host-KPIs falsch: {kpis.get('n_live_hosts')}/{kpis.get('equity_live_hosts')}"

    def t_host_balance_fallback():
        k = NULL_HOST_DOC["live"]["kpis"]
        assert k.get("n_live_hosts") == 1 and k.get("equity_live_hosts") == 500.0, \
            ("Host ohne equity muss Balance-Fallback nutzen, nicht verschwinden: "
             f"{k.get('n_live_hosts')}/{k.get('equity_live_hosts')}")
        assert k.get("equity_total") == 1485.1, \
            f"Gesamtvermoegen ohne Host-Balance: {k.get('equity_total')} (erwartet 1485.1)"
        assert any("ohne Equity" in str(f.get("title")) for f in NULL_HOST_DOC["findings"]), \
            "Fallback muss als Finding sichtbar sein"

    def t_pnl_windows():
        b1 = DOCS["base"]["live"]["fleet"][0]
        b4 = DOCS["base"]["live"]["fleet"][1]
        pd = DOCS["base"]["charts"]["pnl_daily_30d"]
        assert (b1["pnl_7d"], b1["pnl_30d"], b4["pnl_7d"], len(pd)) == \
            (9.5, 29.5, 12.0, 4), \
            f"PnL-Fenster falsch: 7d={b1['pnl_7d']} 30d={b1['pnl_30d']} bot4={b4['pnl_7d']} daily={pd}"

    def t_is_live():
        b1 = DOCS["base"]["live"]["fleet"][0]
        b4 = DOCS["base"]["live"]["fleet"][1]
        assert (b1["is_live"], b4["is_live"], b4["dd_level"], b4["blocked"],
                b1["multi"], b4["open_positions"]) == \
            (False, True, None, False, True, 0), \
            f"is_live/dd/multi falsch: {b1['is_live']}/{b4['is_live']}/{b4['dd_level']}/{b4['blocked']}/{b1['multi']}/{b4['open_positions']}"
        # LIVE/DEMO-Split (13.10.): bot1 = Demo-Bucket MIT live geroutetem Slot
        # (accounts-Sektion) → mixed_slots; bot4 = eigener Live-Bot → False.
        assert (b1["mixed_slots"], b4["mixed_slots"]) == (True, False), \
            f"mixed_slots falsch: b1={b1.get('mixed_slots')} b4={b4.get('mixed_slots')}"

    def t_shadow_kpis():
        k = DOCS["base"]["shadow"]["kpis"]
        assert (k["n_trades_30d"], k["net_30d"], k["n_deployed"]) == (8, 18.0, 2), \
            f"shadow kpis falsch (Mirror-Row muss raus): {k}"

    def t_ranking():
        r0 = DOCS["base"]["shadow"]["ranking"][0]
        r1 = DOCS["base"]["shadow"]["ranking"][1]
        assert (r0["sid"], r0["name"], r0["n"], r0["net"], r0["wr_pct"], r0["pf"],
                r0["tier"]) == \
            (724, "RCP-CLUSTER: fx1_4h_trend_pullback", 4, 12.0, 75.0, 4.0, "B") \
            and r1["sid"] == 317 and len(DOCS["base"]["shadow"]["ranking"]) == 2, \
            f"ranking falsch (30d-Fenster, Mirror raus): {r0} / {r1}"

    def t_challenges_rotation():
        ch = DOCS["base"]["shadow"]["challenges"]
        rot = {r["slot_id"]: r["state"] for r in DOCS["base"]["shadow"]["rotation"]}
        assert (ch[0]["sid"], ch[0]["days"], rot.get("s724"), rot.get("srot"),
                rot.get("s317")) == (999, 8, "held", "challenge", "held"), \
            f"challenge/rotation falsch: {ch} / {rot}"

    def t_curves():
        doc = DOCS["base"]
        b1 = doc["live"]["fleet"][0]
        tec = doc["live"]["total_equity_curve"]
        assert (len(b1["equity_curve"]), len(tec), tec[-1]) == (5, 5, tec[-1]) \
            and tec[-1][1] == 985.0 and len(tec) <= m.THRESH_CURVE_MAX_POINTS, \
            f"curves falsch: fleet={len(b1['equity_curve'])} total={tec[-1]}"

    def t_monthly():
        mp = DOCS["base"]["charts"]["monthly_pnl"]
        cur = mp[-1]
        prev = [e for e in mp if e["month"] == "2026-08"][0]
        assert len(mp) == 12 and (cur["month"], cur["demo_eur"], cur["live_eur"],
                                  cur["shadow_eur"]) == ("2026-09", 29.5, 12.0, 18.0) \
            and prev["demo_eur"] == 100.0 and prev["shadow_eur"] == 49.0, \
            f"monthly_pnl falsch: {cur} / 2026-08: {prev}"

    def t_exposure():
        exp = {e["class"]: e for e in DOCS["base"]["charts"]["exposure"]}
        assert (exp["FX"]["open_positions"], exp["METAL"]["open_positions"],
                exp["FX"]["slots"], exp["METAL"]["slots"],
                exp["FX"]["open_risk_eur"]) == (1, 1, 2, 1, None), \
            f"exposure falsch: {exp}"

    def t_corr():
        c = DOCS["base"]["charts"]["corr"]
        assert (c["labels"], c["matrix"][0][0], c["matrix"][0][1],
                c["matrix"][0][2]) == ([317, 724, 999], 1.0, 1.0, None), \
            f"corr falsch: labels={c['labels']} row0={c['matrix'][0]}"

    def t_sources():
        ids = [s["id"] for s in DOCS["base"]["sources"]]
        expected = {"fx.deploy_registry", "fx.risk_guards", "fx.rotation_policy",
                    "fx.rotation_state", "fx.shadow_trades", "td.spots_all",
                    "fx.balances", "fx.risk_states", "fx.trades",
                    "fx.balance_histories", "fx.positions", "sl.worker_status",
                    "sl.catalog_db", "site.pipeline_status", "overview.decay",
                    "overview.tca"}
        statuses = {s["id"]: s["status"] for s in DOCS["base"]["sources"]}
        assert expected <= set(ids) and statuses["site.pipeline_status"] == "fresh" \
            and statuses["td.spots_all"] == "fresh" \
            and all(s["status"] in ("fresh", "stale", "old", "missing")
                    for s in DOCS["base"]["sources"]), \
            f"sources unvollständig/falsch: missing={expected - set(ids)} pipe={statuses['site.pipeline_status']}"

    def t_verdict_yellow():
        doc = DOCS["base"]   # bot4 ohne risk_state → forced yellow
        comp = doc["verdict"]["components"]
        titles = [f["title"] for f in doc["findings"]]
        assert doc["verdict"]["overall"]["status"] == "yellow" \
            and comp["risk"]["status"] == "yellow" \
            and any("Risiko-Status fehlt" in t for t in titles), \
            f"yellow-Mapping falsch: overall={doc['verdict']['overall']['status']} risk={comp['risk']['status']} titles={titles}"

    def t_verdict_red():
        doc = RED_DOC
        comp = doc["verdict"]["components"]
        assert doc["verdict"]["overall"]["status"] == "red" \
            and comp["shadow"]["status"] == "red" \
            and CALLS["decay"] >= 2 and CALLS["tca"] >= 2, \
            f"red-Mapping falsch: overall={doc['verdict']['overall']['status']} shadow={comp['shadow']['status']} calls={CALLS}"

    def t_decay_ratio_display():
        rows = RED_DOC["shadow"]["decay"]["rows"]
        r0 = [x for x in rows if x.get("bot") == "bot3" and x.get("sid") == 372][0]
        r1 = [x for x in rows if x.get("bot") == "bot2" and x.get("sid") == 663][0]
        assert r0.get("ratio_56") == 0.2148 and r0.get("ratio_28") is None, \
            f"Fenster-Dict-Mapping falsch: {r0.get('ratio_56')!r}/{r0.get('ratio_28')!r}"
        assert r1.get("ratio_56") == 1.5 and r1.get("ratio_28") is None, \
            f"Zahlen-Fallback falsch: {r1.get('ratio_56')!r}"

    def t_v2_live_blocks():
        live = DOCS["base"]["live"]
        accs = live.get("accounts")
        assert isinstance(accs, list) and len(accs) == 2, \
            f"live.accounts fehlt/falsch: {accs}"
        assert all(("ctid" in a and "balance" in a and "pnl_7d" in a
                    and "open_count" in a and "bots" in a) for a in accs), \
            f"live.accounts Felder fehlen: {accs}"
        assert {a["ctid"] for a in accs} == {"2", "99"}, \
            f"Konten falsch: {[a['ctid'] for a in accs]}"
        b1 = live["fleet"][0]
        assert "last_close_h" in b1, f"last_close_h fehlt: {sorted(b1.keys())}"
        assert isinstance(live.get("recent_closes"), list), \
            "recent_closes fehlt/keine Liste"

    def t_v3_capital_basis():
        live = DOCS["base"]["live"]
        accs = {a["ctid"]: a for a in live.get("accounts", [])}
        a99 = accs.get("99")
        assert a99 is not None and a99.get("deposits_eur") == 450.0, \
            f"99: deposits_eur fehlt/falsch: {a99 and sorted(a99.keys())}"
        # account_99 = 50000 raw / 10^2 = 500.0 € → abs = 500 − 450 = 50
        assert a99.get("abs_pnl") == 50.0, f"99: abs_pnl falsch: {a99.get('abs_pnl')}"
        a2 = accs.get("2")
        assert a2 is not None and "deposits_eur" in a2 and a2.get("deposits_eur") is None \
            and a2.get("abs_pnl") is None, \
            f"2 (ohne Basis) muss fail-soft None sein: {a2 and (a2.get('deposits_eur'), a2.get('abs_pnl'))}"

    def t_v4_live_curve():
        # v4 (16.10.2026): zweite Equity-Kurve (Echtgeld-Slot-Host) je Kachel
        live = DOCS["base"]["live"]
        b1 = live["fleet"][0]
        assert b1.get("live_acct") == "99", f"bot1 live_acct falsch: {b1.get('live_acct')}"
        assert isinstance(b1.get("live_curve"), list) and len(b1["live_curve"]) >= 2, \
            f"bot1 live_curve fehlt/zu kurz: {b1.get('live_curve')}"
        b4 = live["fleet"][1]
        assert b4.get("live_acct") is None and b4.get("live_curve") == [], \
            f"bot4 (ohne Host) darf keine Live-Kurve haben: {b4.get('live_acct')!r}"

    def t_verdict_green():
        doc = GREEN_DOC
        assert doc["verdict"]["overall"]["status"] == "green" and \
            all(c["status"] == "green"
                for c in doc["verdict"]["components"].values()), \
            f"green-Mapping falsch: {doc['verdict']['overall']} {[ (k, v['status']) for k, v in doc['verdict']['components'].items() ]}"

    def t_feed_red():
        doc = FEED_DOC
        data = doc["verdict"]["components"]["data"]
        exp = "red" if m.market_open(NOW_DT) else "yellow"
        assert data["status"] == exp and doc["verdict"]["overall"]["status"] == exp, \
            f"feed-rule falsch: data={data['status']} (erwartet {exp}, market_open={doc['market_open']})"

    def t_missing_root():
        ghost = os.path.join(base, "garnicht-da")
        doc = m.build(ghost, ghost, ghost, ghost, now=NOW)
        fleet = doc["live"]["fleet"]
        st = {s["id"]: s["status"] for s in doc["sources"]}
        assert fleet == [] and doc["verdict"]["overall"]["status"] == "yellow" \
            and st["fx.shadow_trades"] == "missing" \
            and st["sl.catalog_db"] == "missing", \
            f"missing-root falsch: fleet={fleet} overall={doc['verdict']['overall']['status']}"

    def t_gates_section():
        g = DOCS["base"]["gates"]
        r = g["release"]
        b = g["blocks_7d"]
        assert r["enabled"] is None and r["classes"] == {} \
            and (r["pre_min"], r["stale"], r["active_now"]) == (30, False, False) \
            and [e["ccy"] for e in r["next"]] == ["USD", "EUR"] \
            and r["next"][0]["event_bz"] == "29.09. 15:30" \
            and r["next"][0]["window_bz"] == "29.09. 15:00–15:30" \
            and (b["total"], b["by_source"], b["by_gate"]) == \
                (2, {"shadow": 1, "executor": 1}, {"release": 2}) \
            and len(b["recent"]) == 2 and b["recent"][0]["sid"] == 596 \
            and b["recent"][0]["ts_bz"] == "28.09. 14:00", \
            f"gates falsch: r={r} b={b}"

    def t_gates_active_classes():
        orig = m._gate_classes
        try:
            m._gate_classes = lambda fx_root: (
                True, {"fx": True, "indices": True, "metals": False})
            doc = run_build(os.path.join(base, "v_gates"), gates_active=True)
            r = doc["gates"]["release"]
            assert (r["enabled"], r["active_now"], r["active_until_bz"]) == \
                (True, True, "14:20") \
                and r["classes"] == {"fx": True, "indices": True, "metals": False} \
                and [e["ccy"] for e in r["next"]] == ["EUR"], \
                f"gates-aktiv/Klassen falsch: {r}"
        finally:
            m._gate_classes = orig

    # Ausführung
    DOCS = {}
    DOCS["base"] = run_build(base)                                   # bot4 leer → yellow
    RED_DOC = run_build(os.path.join(base, "v_red"),
                        decay_rows=[{"bot": "bot3", "sid": 372, "status": "demote",
                                     "reasons": ["pf28 0.83<0.9"],
                                     "ratio": {"28": None, "56": 0.2148}},
                                    {"bot": "bot2", "sid": 663, "status": "ok",
                                     "reasons": [], "ratio": 1.5}])
    GREEN_DOC = run_build(os.path.join(base, "v_green"), with_empty_bot=False)
    FEED_DOC = run_build(os.path.join(base, "v_feed"), with_empty_bot=False,
                         feed_age_s=1200.0)
    # Slot-Host ohne equity (Anti-Fake-Gate: Spot stale): Balance muss als
    # Fallback ins Gesamtvermoegen, nicht das ganze Konto verschwinden.
    NULL_HOST_DOC = run_build(os.path.join(base, "v_nullhost"), host_equity=None)

    ALL_CHECKS = [
        ("schema+top-keys", t_schema),
        ("fleet-discovery", t_fleet),
        ("equity/balance-Skalierung", t_equity),
        ("live: Host-Konten-KPIs", t_live_hosts_kpis),
        ("live: Host-Balance-Fallback", t_host_balance_fallback),
        ("PnL-Fenster 7/30d + daily", t_pnl_windows),
        ("is_live/dd_level/blocked/multi", t_is_live),
        ("shadow-kpis+mirror-exclusion", t_shadow_kpis),
        ("ranking aus catalog", t_ranking),
        ("challenge+rotation", t_challenges_rotation),
        ("curves+total_curve", t_curves),
        ("monthly_pnl 12 Monate", t_monthly),
        ("exposure-Klassen", t_exposure),
        ("corr-Matrix", t_corr),
        ("sources vollständigkeit", t_sources),
        ("verdict YELLOW (Risiko-Status fehlt)", t_verdict_yellow),
        ("verdict RED (decay demote)", t_verdict_red),
        ("decay: ratio 28/56 + Zahlen-Fallback", t_decay_ratio_display),
        ("verdict GREEN (healthy)", t_verdict_green),
        ("feed-rule red@market_open", t_feed_red),
        ("missing-root: kein Crash", t_missing_root),
        ("gates: Sektion fail-soft + Blocks 7d", t_gates_section),
        ("gates: aktiv + Klassen (monkeypatch)", t_gates_active_classes),
        ("v2: Live-Konten + last_close_h + Feed", t_v2_live_blocks),
        ("v3: Einzahlungs-Basis (deposits_eur/abs_pnl)", t_v3_capital_basis),
        ("v4: Zweite Kurve (live_curve je Kachel)", t_v4_live_curve),
    ]
    for name, fn in ALL_CHECKS:
        check(name, fn)

    shutil.rmtree(base, ignore_errors=True)
    print(f"\n{len(ALL_CHECKS) - len(failures)}/{len(ALL_CHECKS)} PASS, {len(failures)} FAIL")
    if failures:
        print("FAILS:", failures)
        sys.exit(1)
    print("ALLE PASS")


if __name__ == "__main__":
    main()