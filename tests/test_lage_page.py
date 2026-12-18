#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Struktur-/Build-Tests fuer die System-Lage auf der Startseite (18.12.2026).

Prueft: Pflicht-IDs (neu + alte Detail-IDs erhalten), Nav-Label "Lage",
Lage-JSON-Anbindung im Inline-JS, build_page-Smoke.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE.parent
sys.path.insert(0, str(SITE))

SRC = SITE / "src" / "content" / "index.html"
NAV = SITE / "src" / "data" / "nav.json"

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


class IdCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == "id" and v:
                self.ids.add(v)


def main():
    raw = SRC.read_text(encoding="utf-8")
    p = IdCollector()
    p.feed(raw)
    ids = p.ids
    required = [
        "overview-page", "hero", "hero-amp", "hero-headline", "hero-summary",
        "hero-facts", "hero-why", "data-age",
        "lage-decisions-sec", "lage-decisions", "lage-auto-sec", "lage-auto",
        "lage-auto-title", "lage-next", "lage-autonomy-sec", "lage-autonomy",
        "lage-watch-sec", "lage-watch",
        # alte Detail-IDs muessen erhalten bleiben (Test overview_page)
        "gates-strip", "gate-market", "gate-release", "gate-next", "gate-blocks",
        "verdict-components", "comp-lab", "comp-shadow", "comp-demo_live",
        "comp-risk", "comp-data", "findings", "detail-links", "lab-block",
        "lab-worker", "lab-queue", "lab-7d", "charts-block", "chart-equity",
        "chart-pnl-daily", "chart-monthly", "chart-corr", "chart-tca",
        "chart-exposure", "sources", "diagnose",
    ]
    missing = [i for i in required if i not in ids]
    check(f"Pflicht-IDs ({len(required)})", not missing, missing)

    check("Lage-Hero ohne technisches Urteil als H1",
          'id="hero-headline">System-Lage' in raw)
    check("Details zugeklappt (details#diagnose ohne open)",
          'id="diagnose"' in raw and '<details class="ov-diag" id="diagnose">' in raw)
    check("fetch /api/lage/lage.json", "'/api/lage/lage.json'" in raw)
    check("renderLage + Unterfunktionen definiert",
          all(f in raw for f in ("function renderLage(", "function renderLageDecisions(",
                                 "function renderLageAuto(", "function renderLageAutonomy(",
                                 "function renderLageWatch(", "renderLage(L)")))
    check("Hero-Fallback wenn Lage fehlt",
          "if (!(_lastLage && _lastLage.status))" in raw)
    check("Charts werden bei zugeklappten Details nicht erzwungen",
          "if (_vis && _vis.clientWidth === 0) return;" in raw)
    check("Themen-ID-Chip + Kopieren im Inline-JS",
          "lg-topic" in raw and "navigator.clipboard.writeText(t)" in raw)
    check("Ueberlegungen-Block im Inline-JS/CSS",
          "lg-cons" in raw and "d.considerations" in raw)

    nav = json.loads(NAV.read_text(encoding="utf-8"))
    first = (nav.get("links") or [{}])[0]
    check("Nav: erster Eintrag ist Lage → /",
          first.get("label") == "Lage" and first.get("href") == "/", first)

    # JS-Syntax
    node = "/usr/local/bin/node" if os.path.exists("/usr/local/bin/node") else "node"
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", raw, re.S)
    ok_all = True
    for i, body in enumerate(scripts):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
            tf.write(body)
            tmp = tf.name
        r = subprocess.run([node, "--check", tmp], capture_output=True, text=True)
        os.unlink(tmp)
        ok_all = ok_all and r.returncode == 0
        check(f"node --check inline script #{i + 1}", r.returncode == 0, r.stderr[:200])
    check("mind. 1 annotierter Inline-Script-Block", len(scripts) >= 1)

    # build_page-Smoke
    import build  # site/build.py
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "index.html")
        rc = build.build_page(os.path.relpath(SRC, SITE), out)
        built = Path(out).read_text(encoding="utf-8") if os.path.exists(out) else ""
    check("build_page rc 0", rc in (0, None), rc)
    check("Build-Output enthaelt lage.json", "lage.json" in built)
    check("Build-Output enthaelt Lage-IDs", 'id="lage-decisions"' in built and 'id="lage-auto"' in built)
    check("Build-Output ohne unersetzte '{{'", "{{" not in built)

    print(f"\nLAGE-PAGE-STRUCT: {PASS} PASS / {FAIL} FAIL")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
