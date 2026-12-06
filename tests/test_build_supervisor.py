#!/usr/bin/env python3
"""Tests fuer build_supervisor_status.py (Datenlayer /supervisor, schema supervisor_v1).

Isoliert: SUPERVISOR_OUT + SB_DIR/OPS_DIR/FX_DIR/MISSION_DIR auf temp-Fixtures —
schreibt NIE in api/. Ausfuehrung: cd site && /usr/bin/python3 tests/test_build_supervisor.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
BUILDER = SITE / "build_supervisor_status.py"


def _write(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


class TestBuildSupervisor(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp(prefix="supervisor-builder-test-"))
        self.sb = self.td / "sb"
        self.ops = self.td / "ops"
        self.fx = self.td / "fx"
        self.mi = self.td / "mi"
        self.out = self.td / "out" / "supervisor.json"
        now = datetime.now(timezone.utc)

        # --- Strategy-Board ---
        _write(self.sb / "weekly_review_2026-W41.json", {
            "week": "2026-W41",
            "recommendations": {"n": 1, "items": [
                {"source": "advisor", "target": "bot1/main", "action": "pull",
                 "priority": "high", "text": "X"}]},
            "portfolio": {"demo": {"bots": [{"bot": "bot1", "pnl7d": 1.0}]}},
            "live_accounts": {"bots": [{"bot": "bot9", "balance": 100.0,
                                        "parity_state": "ok"}]},
            "lever": {"milestones_top": []}, "costs": {}, "macro": {}, "notes": [],
        })
        _write(self.sb / "applied_2026-W41.json", {
            "applied_at": "2026-10-04T01:02:07+00:00",
            "seeds_new": ["a", "b"],
            "seeds_skipped": [],
            "cluster_edits": [["recipe_clusters.json", "c1", "a"]],
            "tiers_added": ["c1"],
            "retires_applied": ["old"],
            "watches_added": [{"sid": 1, "kind": "debug"}],
            "watches_closed": [],
        })
        _write(self.sb / "gate_evidence_2026-W41.json", {"generated_at": None, "candidates": []})
        cj_lines = []
        for i in range(3):
            ts = (now - timedelta(days=i)).isoformat(timespec="seconds")
            cj_lines.append(json.dumps({"ts_recorded": ts, "typ": "seed", "key": "k",
                                        "datum": "2026-10-04"}))
        # rotation_fill: einer in der laufenden Woche, einer 10 Tage alt — der
        # Wochenzaehler darf nur den frischen sehen (vorher zaehlte er alle).
        cj_lines.append(json.dumps({
            "ts_recorded": (now - timedelta(days=1)).isoformat(timespec="seconds"),
            "typ": "rotation_fill", "key": "bot1:r3:932", "datum": "neu"}))
        cj_lines.append(json.dumps({
            "ts_recorded": (now - timedelta(days=10)).isoformat(timespec="seconds"),
            "typ": "rotation_fill", "key": "bot2:r5:953", "datum": "alt"}))
        (self.sb / "change_journal.jsonl").write_text(
            "\n".join(cj_lines) + "\n", encoding="utf-8")

        # --- Ops ---
        _write(self.ops / "state.json", {"known": {}, "resolved_recent": [],
                                         "last_run_utc": "2026-10-09T10:20:36+00:00"})

        # --- FX / Rotation ---
        (self.fx / "data" / "rotation").mkdir(parents=True, exist_ok=True)
        (self.fx / "data" / "bot3_slot_history.jsonl").write_text("", encoding="utf-8")
        (self.fx / "data" / "rotation" / "rotation_log.jsonl").write_text("", encoding="utf-8")
        _write(self.fx / "data" / "rotation" / "portfolio_review.json", {
            "generated": "2026-10-12T04:12:00+00:00",
            "findings": ["Challenge-KPI: 7 Fills / 0 Fails"],
            "open_recommendations": [
                {"slot": "bot1::main", "action": "pull_candidate", "days_open": 6.1, "level": "warn"}],
            "tracking_error": [
                {"bot": "bot1", "slot": "main", "sid": 101, "delta_own_vs_live": 40.0}],
            "challenge_kpi": {"fills": 7, "fails": 0, "conversion_pct": 100.0},
        })

        # --- Regionen-KPI (Index-Fill-Policy F1A) ---
        _write(self.fx / "config" / "index_regions.json", {
            "region_order": {"ASIA": 0, "EU": 1, "US": 2},
            "bands": {"ASIA": {"min": 0, "max": 2, "ziel": 1},
                      "EU": {"min": 1, "max": 3, "ziel": 1},
                      "US": {"min": 1, "max": 3, "ziel": 1}},
            "symbol_to_region": {"US500": "US", "GER40": "EU", "JP225": "ASIA"},
        })
        now_iso2 = now.isoformat(timespec="seconds")
        old_iso2 = (now - timedelta(days=10)).isoformat(timespec="seconds")
        (self.fx / "data" / "bot5_trades.jsonl").write_text("\n".join(json.dumps(x) for x in [
            {"symbol": "GER40", "timestamp": now_iso2, "cTrader_profit": 4.0, "status": "tp_sl_closed"},
            {"symbol": "JP225", "timestamp": old_iso2, "cTrader_profit": 99.0, "status": "tp_sl_closed"},
            {"symbol": "EURUSD", "timestamp": now_iso2, "cTrader_profit": 7.0, "status": "tp_sl_closed"},
        ]) + "\n", encoding="utf-8")
        _write(self.fx / "data" / "bot5_positions_live.json", [{"symbol": "GER40"}])

        # --- Missionen ---
        _write(self.mi / "m-x.json", {
            "mission_id": "m-x", "title": "X", "status": "active", "goal": "g",
            "stages": [
                {"id": "s1", "title": "Gate", "type": "dev", "status": "pending",
                 "gate": {"kind": "k", "state": "pending", "reason": "r"}}],
        })
        (self.mi / "proposals.jsonl").write_text(json.dumps(
            {"title": "P", "goal": "G", "by": "board", "status": "open"}) + "\n",
            encoding="utf-8")
        nowts = now.isoformat(timespec="seconds")
        oldts = (now - timedelta(days=8)).isoformat(timespec="seconds")
        mlog = [
            {"ts": nowts, "mission_id": "m-x", "event": "gate_approved", "text": "", "auto": True},
            {"ts": nowts, "mission_id": "m-x", "event": "gate_approved", "text": "", "auto": True},
            {"ts": nowts, "mission_id": "-", "event": "proposal_approved", "text": "#1", "auto": True},
            {"ts": nowts, "mission_id": "m-x", "event": "auto_release_refused",
             "text": "deny:live", "auto": True},
            {"ts": nowts, "mission_id": "m-x", "event": "gate_approved", "text": "manuell"},
            {"ts": oldts, "mission_id": "m-x", "event": "gate_approved", "text": "", "auto": True},
        ]
        (self.mi / "mission_log.jsonl").write_text(
            "\n".join(json.dumps(e) for e in mlog) + "\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def build(self):
        env = dict(os.environ,
                   SUPERVISOR_OUT=str(self.out),
                   SB_DIR=str(self.sb), OPS_DIR=str(self.ops),
                   FX_DIR=str(self.fx), MISSION_DIR=str(self.mi))
        env.pop("PYTHONPATH", None)
        r = subprocess.run([sys.executable or "/usr/bin/python3", str(BUILDER)],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(self.out.read_text(encoding="utf-8"))

    def test_schema_and_next_board_run(self):
        d = self.build()
        self.assertEqual(d["schema"], "supervisor_v1")
        self.assertIn("next_board_run", d)
        nbr = datetime.fromisoformat(d["next_board_run"])
        self.assertGreater(nbr, datetime.now(timezone.utc))

    def test_portfolio_review_block(self):
        d = self.build()
        pr = d["portfolio_review"]
        self.assertEqual(pr["challenge_kpi"]["conversion_pct"], 100.0)
        self.assertEqual(len(pr["open_recs_aged"]), 1)
        self.assertEqual(len(pr["tracking_error_flags"]), 1)
        self.assertTrue(any(s["name"] == "portfolio_review" for s in d["sources"]))

    def test_autonomy_applied_numbers(self):
        d = self.build()
        au = d["autonomy"]
        self.assertEqual(au["week"], "2026-W41")
        ap = au["applied"]
        for k in ("seeds", "cluster_edits", "tiers", "retires", "watches", "rotation_fills"):
            self.assertIn(k, ap)
            self.assertIsInstance(ap[k], int)
        self.assertEqual(ap["seeds"], 2)
        self.assertEqual(ap["cluster_edits"], 1)
        self.assertEqual(ap["tiers"], 1)
        self.assertEqual(ap["retires"], 1)
        self.assertEqual(ap["watches"], 1)
        self.assertEqual(ap["rotation_fills"], 1,
                         "rotation_fills muss auf die laufende Woche filtern")

    def test_auto_releases_counts(self):
        d = self.build()
        ar = d["autonomy"]["auto_releases"]
        y, w, _ = datetime.now(timezone.utc).isocalendar()
        self.assertEqual(ar["week"], f"{y}-W{w:02d}")
        self.assertEqual(ar["gates"], 2)
        self.assertEqual(ar["proposals"], 1)
        self.assertEqual(ar["refused"], 1)

    def test_waiting_user_consistent_with_gates(self):
        d = self.build()
        wu = d["autonomy"]["waiting_user"]
        self.assertEqual(wu["gates_open"], 1)
        self.assertEqual(wu["proposals_open"], 1)
        items = wu["items"]
        self.assertLessEqual(len(items), 5)
        self.assertEqual(items[0]["kind"], "gate")
        self.assertEqual(items[0]["mission"], "m-x")
        self.assertEqual(items[0]["stage"], "s1")
        self.assertEqual(items[0]["reason"], "r")

    def test_activity_and_atomic_output(self):
        d = self.build()
        act = d["activity"]
        self.assertEqual(len(act), 14)
        self.assertTrue(all(isinstance(x, int) for x in act))
        self.assertEqual(sum(act), 5)  # 3 seed + 2 rotation_fill (Fixture)
        self.assertTrue(self.out.exists())
        self.assertFalse((self.out.parent / (self.out.name + ".tmp")).exists())


    def test_regionen_kpi(self):
        d = self.build()
        rk = d["regionen_kpi"]
        self.assertEqual(rk["bot"], "bot5")
        self.assertEqual(rk["regions"], ["ASIA", "EU", "US"])
        self.assertTrue(rk["config_ok"])
        by = {x["region"]: x for x in rk["ist"]}
        self.assertEqual(by["EU"]["open"], 1)
        self.assertEqual(by["EU"]["fills_7d"], 1)          # JP225 liegt ausserhalb 7d
        self.assertEqual(by["EU"]["netto_7d"], 4.0)
        self.assertFalse(by["EU"]["unter_ziel"])
        self.assertTrue(by["ASIA"]["unter_ziel"])
        self.assertEqual(by["US"]["fills_7d"], 0)
        self.assertEqual(rk["unmapped_7d"], 1)             # EURUSD ohne Region
        self.assertEqual(rk["status"], "unter_ziel")       # ASIA offen 0 < Ziel 1
        self.assertTrue(any(s["name"] == "index_regions_config" for s in d["sources"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
