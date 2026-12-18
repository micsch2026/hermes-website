#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests fuer build_lage_status.py (System-Lage-Datenlayer, 18.12.2026).

Prueft: Entscheidungskarte (Echtgeld-Swap mit Evidenz), Automatik-Block aus
Rotation/Shadow/Lab/Gates/Board, Gesamtstatus (gelb bei offener Entscheidung,
gruen ohne), Beobachten-Liste, keine Crashs bei leeren Quellen.
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SITE))

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}  {detail}")


def _w(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)


def _wl(path, rows):
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def main():
    td = tempfile.mkdtemp(prefix="lage_test_")
    now = datetime(2026, 12, 18, 9, 30, tzinfo=timezone.utc)
    recent = (now - timedelta(days=1)).isoformat()
    old = (now - timedelta(days=40)).isoformat()

    overview = {
        "verdict": {
            "overall": {"status": "red", "headline": "ROT: 4 kritische Probleme", "why": ["x"]},
            "components": {
                "lab": {"status": "green", "why": []},
                "shadow": {"status": "red", "why": []},
                "demo_live": {"status": "yellow", "why": []},
                "risk": {"status": "yellow", "why": [
                    "bot1: 6,1 % unter Höchststand — Warnung",
                    "bot3: 5,7 % unter Höchststand — Warnung"]},
                "data": {"status": "green", "why": []},
            },
        },
        "live": {
            "accounts": [
                {"ctid": "1", "balance": 1063.3, "open_count": 0},
                {"ctid": "2", "balance": 880.42, "open_count": 0},
                {"ctid": "3", "balance": 1789.31, "open_count": 0},
            ],
            "kpis": {"equity_demo": 10719.39, "open_positions": 4},
        },
        "lab": {"strategies_7d": {"total": 26, "by_tier": {"A": 4, "B": 22}}},
        "gates": {"blocks_7d": {"total": 3162, "by_gate": {"event_post": 2558, "release": 437}}},
        "execution_guard": {"tca": {"p90_bps": 2.48}},
        "shadow": {"decay": {"counts": {"total": 19}, "rows": [
            {"bot": "bot1", "sid": 708, "is_live": False, "status": "demote"},
            {"bot": "bot5", "sid": 786, "is_live": False, "status": "demote"},
            {"bot": "bot7", "sid": 940, "is_live": False, "status": "demote"},
            {"bot": "bot9", "sid": 751, "is_live": True, "status": "tableau"},
        ]}},
    }
    supervisor = {"next_board_run": "2026-12-20T02:00:00+00:00"}
    ledger = {"items": {
        "swap:bot9:s751_9:751:1088": {
            "status": "open", "owner": "Michael", "cls": "live", "kind": "Live-Swap",
            "title": "bot9/s751_9 Halter #751 → #1088", "age_days": 3, "due_on": "2026-12-22",
            "reason": "user_gate — Echtgeld-Freigabe; Kandidat #1088, Score 4.9672, 6.6229€/Trade, n=24",
        },
        "loop:free_slots": {"status": "parked", "owner": "Rotation/Board", "title": "6 freie Plätze"},
    }}
    decay = {"bots": [
        {"bot": "bot9", "sid": 751, "status": "tableau", "is_live": True,
         "live": {"56": {"n": 21, "net_sum": -16.78, "pf": 0.6181},
                  "28": {"n": 13, "net_sum": 1.88, "pf": 1.0876}}},
        {"bot": "bot1", "sid": 708, "status": "demote", "is_live": False,
         "live": {"28": {"n": 10, "net_sum": -4.15, "pf": 0.84}}},
    ]}
    shadow_state = {"start_date": {"835": recent, "975": recent, "422": old}}
    rotation = [
        {"ts": recent, "run_id": "r1", "action": "would_swap", "bot": "bot9", "slot_id": "s751_9",
         "holder_before": 751, "holder_after_would": 1088,
         "candidate": {"strategy_id": 1088, "score": 4.9672, "eur_per_trade": 6.6229, "n_class": 24}},
        {"ts": recent, "run_id": "r1", "action": "apply_refused", "reason": "user_gate", "bot": "bot9",
         "slot_id": "s751_9", "holder_before": 751, "holder_after": 1088, "risk_pct": 2.0,
         "risk_source": "tree"},
        {"ts": recent, "action": "applied", "bot": "bot3", "slot_id": "srot"},
        {"ts": recent, "action": "demote", "bot": "bot5", "slot_id": "irot"},
        {"ts": recent, "action": "challenge_start", "bot": "bot5", "slot_id": "i4"},
        {"ts": recent, "action": "challenge_extend", "bot": "bot7", "slot_id": "m3"},
        {"ts": old, "action": "applied", "bot": "bot10", "slot_id": "st1"},
    ]
    applied = {"applied_at": "2026-12-13T02:01:42+00:00", "seeds_new": ["sb_x"],
               "watches_added": [{"sid": 1095}], "changed": ["a", "b", "c"]}

    _w(os.path.join(td, "overview.json"), overview)
    _w(os.path.join(td, "supervisor.json"), supervisor)
    _w(os.path.join(td, "ledger.json"), ledger)
    _w(os.path.join(td, "decay.json"), decay)
    _w(os.path.join(td, "shadow_state.json"), shadow_state)
    _w(os.path.join(td, "selected.json"), [1, 2, 3])
    _wl(os.path.join(td, "rotation.jsonl"), rotation)
    _w(os.path.join(td, "applied_2026-W51.json"), applied)

    # FX-Konfig + Shadow-Trades fuer die Ueberlegungen der Live-Swap-Karte
    fxcfg = os.path.join(td, "fxcfg")
    os.makedirs(fxcfg, exist_ok=True)
    with open(os.path.join(fxcfg, "bot9_multi.toml"), "w", encoding="utf-8") as fh:
        fh.write('[[slots]]\nid = "s751_9"\nstrategy_id = 751\nrisk_pct = 0.5\n'
                 'assets = ["AUDCAD", "EURAUD", "GBPAUD", "GBPUSD"]\n')
    _w(os.path.join(fxcfg, "deploy_registry.json"), {"bots": {"bot9": {"account_id": 1, "is_live": True}}})
    _w(os.path.join(fxcfg, "lab1088_tree.json"), {"risk_pct": 2.0, "timeframe": "1h",
                                                  "pairs": ["AUDJPY", "EURJPY"]})
    sh = [{"strategy_id": 1088, "net_pnl": v, "risk_eur": 10.0}
          for v in ([42.95, 41.96, 41.27] + [5.0] * 6 + [2.77] + [0.0] * 14)]
    _wl(os.path.join(td, "shadow_trades.jsonl"), sh)

    os.environ["OVERVIEW_JSON"] = os.path.join(td, "overview.json")
    os.environ["SUPERVISOR_JSON"] = os.path.join(td, "supervisor.json")
    os.environ["DECISIONS_LEDGER"] = os.path.join(td, "ledger.json")
    os.environ["DECAY_JSON"] = os.path.join(td, "decay.json")
    os.environ["SHADOW_STATE"] = os.path.join(td, "shadow_state.json")
    os.environ["SHADOW_SELECTED"] = os.path.join(td, "selected.json")
    os.environ["ROTATION_LOG"] = os.path.join(td, "rotation.jsonl")
    os.environ["SB_DIR"] = td
    os.environ["FX_CONFIG_DIR"] = os.path.join(td, "fxcfg")
    os.environ["SHADOW_TRADES"] = os.path.join(td, "shadow_trades.jsonl")
    os.environ["LAGE_OUT"] = os.path.join(td, "lage.json")

    sys.modules.pop("build_lage_status", None)
    import build_lage_status as bls  # noqa: E402
    doc = bls.build_doc(now=now)

    st = doc["status"]
    check("status gelb bei 1 offener Entscheidung", st["level"] == "yellow", st["level"])
    check("headline nennt die Entscheidung", "Entscheidung wartet" in st["headline"], st["headline"])
    check("Fakt Echtgeld summiert 3 Konten", st["facts"][0]["value"] == "3.733 €", st["facts"][0])
    check("Fakt Echtgeld: 0 offene Positionen", "0 offene Positionen" in st["facts"][0]["detail"])

    ds = doc["decisions"]
    check("genau 1 offene Michael-Entscheidung", len(ds) == 1, [d.get("key") for d in ds])
    d = ds[0] if ds else {}
    check("Titel im Klartext", d.get("headline") == "bot9: Halter #751 durch #1088 ersetzen?", d.get("headline"))
    check("Optionen A/B mit Empfehlung", len(d.get("options", [])) == 2 and d.get("recommended") == "A"
          and "Empfehlung" in d["options"][0], d.get("options"))
    check("Themen-ID fuer Chat-Antwort (T-XXXX)",
          bool(d.get("topic")) and d["topic"].startswith("T-") and len(d["topic"]) == 6, d.get("topic"))
    check("Antwort-Hinweis nennt die Themen-ID",
          ("„%s: A“" % d.get("topic")) in (d.get("answer_hint") or "")
          and ("„%s: B“" % d.get("topic")) in (d.get("answer_hint") or ""), d.get("answer_hint"))
    cons = " | ".join(d.get("considerations") or [])
    check("Ueberlegungen: Risiko 0,5 -> 2,0 % mit Euro-Wirkung",
          "0,5 % → 2,0 %" in cons and "≈5 €" in cons and "≈21 €" in cons
          and "1.063 €" in cons, cons)
    check("Ueberlegungen: 28-Tage-Gegenlicht zum 56-Tage-Fenster",
          "Gegenlicht" in cons and "+1,88 €" in cons and "21 Live-Trades" in cons, cons)
    check("Ueberlegungen: Shadow-Erwartung auf Slot-Risiko skaliert",
          "6,62 € je Trade" in cons and "3,52 €" in cons, cons)
    check("Ueberlegungen: Klumpenrisiko Top-3",
          "79 %" in cons and "3 besten" in cons and "Median-Trade" in cons, cons)
    ev = " ".join(d.get("evidence", []))
    check("Evidenz: Kandidat 6,62 EUR/Trade + 24 Trades", "6,62" in ev and "24 Trades" in ev, ev)
    check("Evidenz: Halter-Verschleiss mit PF", "Gewinnfaktor 0,62" in ev, ev)
    check("Wenn nichts tust: Halter bleibt", "#751 bleibt im Platz" in (d.get("if_nothing") or ""), d.get("if_nothing"))
    check("Frist berechnet", "noch 4 Tage" in (d.get("deadline") or ""), d.get("deadline"))

    auto_items = doc["auto"]["items"]
    labels = [i["label"] for i in auto_items]
    check("Automatik: 5 Bloecke", len(auto_items) == 5, labels)
    rot = next((i["text"] for i in auto_items if i["label"] == "Demo-Plätze"), "")
    check("Automatik Rotation: besetzt + herabgestuft + Challenge", "Platz neu besetzt (bot3)" in rot
          and "herabgestuft (bot5)" in rot and "Platz-Wettbewerb" in rot, rot)
    sh = next((i["text"] for i in auto_items if i["label"] == "Shadow"), "")
    check("Automatik Shadow: 2 neu, 3 aktiv", "2 Strategien neu" in sh and "3 aktiv" in sh, sh)
    fab = next((i["text"] for i in auto_items if i["label"] == "Strategie-Fabrik"), "")
    check("Automatik Fabrik: 26 geprueft, 4 Top-Stufe", "26 Strategien" in fab and "4 davon" in fab, fab)
    prot = next((i["text"] for i in auto_items if i["label"] == "Schutz"), "")
    check("Automatik Schutz: 3162 / 2558 Termine", "3162" in prot and "2558 rund um Termine" in prot, prot)
    board = next((i["text"] for i in auto_items if i["label"] == "Wochen-Board"), "")
    check("Automatik Board: Beschluss uebernommen", "1 neue Idee" in board and "automatisch übernommen" in board, board)
    check("Naechster Schritt gesetzt", "Wochen-Board" in doc["auto"]["next_step"], doc["auto"]["next_step"])

    check("Autonomie: 2 Listen", len(doc["autonomy"]["automatic"]) >= 3 and len(doc["autonomy"]["yours"]) >= 1)
    w = " ".join(x["text"] for x in doc["watch"])
    check("Beobachten: Demo-Verschleiss (3 Bots)", "3 Demo-Strategien" in w and "bot1, bot5, bot7" in w, w)
    check("Beobachten: TCA-Warnung", "2,48" in w, w)
    check("Beobachten: Risiko 2 Bots", "2 Bots mit Abstand" in w, w)

    # gruener Fall: keine offenen Entscheidungen
    _w(os.path.join(td, "ledger.json"), {"items": {"loop:free_slots": {"status": "parked"}}})
    sys.modules.pop("build_lage_status", None)
    import build_lage_status as bls2  # noqa: E402
    doc2 = bls2.build_doc(now=now)
    check("ohne Entscheidungen: gruen", doc2["status"]["level"] == "green", doc2["status"]["level"])
    check("ohne Entscheidungen: 'nichts zu tun'", "nichts zu tun" in doc2["status"]["headline"], doc2["status"]["headline"])

    # roter Fall: Daten rot
    ov2 = json.loads(json.dumps(overview))
    ov2["verdict"]["components"]["data"]["status"] = "red"
    _w(os.path.join(td, "overview.json"), ov2)
    sys.modules.pop("build_lage_status", None)
    import build_lage_status as bls3  # noqa: E402
    doc3 = bls3.build_doc(now=now)
    check("Daten rot -> Status rot", doc3["status"]["level"] == "red", doc3["status"]["level"])

    print(f"\nBUILD-LAGE: {PASS} PASS / {FAIL} FAIL")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
