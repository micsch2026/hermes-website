#!/usr/bin/env python3
"""build_lage_status.py — Datenlayer fuer die System-Lage auf der Startseite.

Ein Ort fuer: Wie laeuft das System? Was muss Michael entscheiden? Was hat das
System in den letzten 7 Tagen selbst erledigt? Was laeuft nur mit Freigabe?

Quellen (nur lesen, keine Seiteneffekte):
  api/overview/overview.json          Betrieb, Echtgeld/Demo, Verschleiss, Gates
  api/supervisor/supervisor_status.json  Wochen-Board, Ops
  ~/.hermes/reports/decisions/ledger.json  offene Echtgeld-Entscheidungen (Owner Michael)
  api/overview/decay_latest.json      Verschleiss-Details je Strategie
  fx-bot/data/shadow/shadow_state.json + selected_ids.json  Shadow-Aufnahmen
  fx-bot/data/rotation/rotation_log.jsonl  Platztausch/Challenge der letzten 7 d
  strategy-lab/data/strategy_board/applied_2026-W*.json  letzter Board-Beschluss

Schreibt atomar api/lage/lage.json (schema lage_v1).
Usage: python3 build_lage_status.py [--print-keys]
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter

try:
    import tomllib
except Exception:  # pragma: no cover
    tomllib = None
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    BERLIN = ZoneInfo("Europe/Berlin")
except Exception:  # pragma: no cover
    BERLIN = timezone(timedelta(hours=2))

SITE = Path(__file__).resolve().parent
OVERVIEW = Path(os.environ.get("OVERVIEW_JSON", SITE / "api" / "overview" / "overview.json"))
SUPERVISOR = Path(os.environ.get("SUPERVISOR_JSON",
                                 SITE / "api" / "supervisor" / "supervisor_status.json"))
DECAY = Path(os.environ.get("DECAY_JSON", SITE / "api" / "overview" / "decay_latest.json"))
LEDGER = Path(os.environ.get("DECISIONS_LEDGER",
                             "/root/.hermes/reports/decisions/ledger.json"))
SHADOW_STATE = Path(os.environ.get("SHADOW_STATE",
                                   "/root/fx-bot/data/shadow/shadow_state.json"))
SELECTED = Path(os.environ.get("SHADOW_SELECTED",
                               "/root/fx-bot/data/shadow/selected_ids.json"))
ROTATION_LOG = Path(os.environ.get("ROTATION_LOG",
                                   "/root/fx-bot/data/rotation/rotation_log.jsonl"))
SB = Path(os.environ.get("SB_DIR", "/root/strategy-lab/data/strategy_board"))
FX_CONFIG = Path(os.environ.get("FX_CONFIG_DIR", "/root/fx-bot/config"))
SHADOW_TRADES = Path(os.environ.get("SHADOW_TRADES",
                                    "/root/fx-bot/data/shadow/shadow_trades.jsonl"))
OUT = Path(os.environ.get("LAGE_OUT", SITE / "api" / "lage" / "lage.json"))

NOW = datetime.now(timezone.utc)
WINDOW_DAYS = 7

DECAY_PLAIN = {
    "tableau": "aus dem Shadow entfernen",
    "demote": "herabstufen",
    "watch": "weiter beobachten",
    "ok": "stabil lassen",
    "insufficient": "noch zu wenig Daten",
}


def _read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default if default is not None else {}


def _read_jsonl(path):
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def _parse_ts(raw):
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _bz(iso_or_dt):
    try:
        dt = iso_or_dt if isinstance(iso_or_dt, datetime) else datetime.fromisoformat(
            str(iso_or_dt).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(BERLIN).strftime("%d.%m.%Y %H:%M")
    except Exception:
        return "—"


def _eur0(v):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return "—"
    sign = "−" if n < 0 else ""
    n = abs(n)
    s = f"{n:,.0f}".replace(",", ".")
    return f"{sign}{s} €"


def _eur2(v):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return "—"
    sign = "−" if n < 0 else "+"
    s = f"{abs(n):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sign}{s} €"


def _num(v, digits=2):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return "—"
    return f"{n:.{digits}f}".replace(".", ",")


def _days_until(date_str, now):
    try:
        target = datetime.fromisoformat(str(date_str)).date()
    except ValueError:
        return None
    return (target - now.astimezone(BERLIN).date()).days


# ── Entscheidungen ──────────────────────────────────────────────────────────

def _decay_row(sid, bot, decay):
    best = None
    for row in (decay.get("bots") or []):
        if not isinstance(row, dict):
            continue
        if row.get("sid") != sid:
            continue
        if bot and row.get("bot") and row.get("bot") != bot:
            continue
        best = row
        break
    return best


def _decay_evidence(row):
    """Kurztext aus der Verschleiss-Pruefung (laengstes verfuegbares Fenster)."""
    if not isinstance(row, dict):
        return ""
    status = str(row.get("status") or "")
    if status not in ("tableau", "demote", "watch"):
        return ""
    data = row.get("live") or row.get("sim") or {}
    win = None
    for key in ("56", "28"):
        w = (row.get("live") or {}).get(key) or {}
        if (w.get("n") or 0) > 0:
            win = w
            break
    if win is None:
        for key in ("56", "28"):
            w = (row.get("sim") or {}).get(key) or {}
            if (w.get("n") or 0) > 0:
                win = w
                break
    bits = []
    if win:
        bits.append(f"{int(win.get('n') or 0)} Trades")
        bits.append(_eur2(win.get("net_sum")))
        if win.get("pf") is not None:
            bits.append(f"Gewinnfaktor {_num(win.get('pf'))}")
    rec = DECAY_PLAIN.get(status, status)
    tail = f" — die Verschleiß-Prüfung empfiehlt: {rec}" if status in DECAY_PLAIN else ""
    return (", ".join(bits) + tail) if bits else ""


def _topic_for(key, it):
    """Themen-ID (z. B. T-KCB2): aus dem Ledger, sonst aus derselben Logik wie decision_ledger."""
    t = it.get("topic") if isinstance(it, dict) else None
    if t:
        return str(t)
    try:
        scripts = os.path.expanduser("~/.hermes/scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        from decision_ledger import topic_id
        return topic_id(key)
    except Exception:
        return ""


def _slot_cfg(bot, slot_id):
    if tomllib is None:
        return {}
    try:
        with open(FX_CONFIG / f"{bot}_multi.toml", "rb") as fh:
            cfg = tomllib.load(fh)
    except Exception:
        return {}
    for slot in (cfg.get("slots") or []):
        if isinstance(slot, dict) and str(slot.get("id")) == str(slot_id):
            return slot
    return {}


def _bot_account_id(bot):
    reg = _read_json(FX_CONFIG / "deploy_registry.json", {})
    b = (reg.get("bots") or {}).get(bot) if isinstance(reg, dict) else None
    return str((b or {}).get("account_id") or "") if isinstance(b, dict) else ""


def _account_balance(ov, ctid):
    for a in (((ov or {}).get("live") or {}).get("accounts") or []):
        if not isinstance(a, dict):
            continue
        if str(a.get("ctid") or a.get("account_id") or "") == str(ctid) and ctid:
            try:
                return float(a.get("balance"))
            except (TypeError, ValueError):
                return None
    return None


def _shadow_sid_stats(sid):
    """n, netto, Median, Top-3-Anteil, mittleres Risiko aus shadow_trades.jsonl."""
    nets, risks = [], []
    try:
        with open(SHADOW_TRADES, encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if str(r.get("strategy_id")) != str(sid):
                    continue
                try:
                    nets.append(float(r.get("net_pnl") or 0))
                except (TypeError, ValueError):
                    continue
                try:
                    rv = r.get("risk_eur")
                    if rv is not None:
                        risks.append(float(rv))
                except (TypeError, ValueError):
                    pass
    except OSError:
        return None
    if not nets:
        return None
    total = sum(nets)
    srt = sorted(nets, reverse=True)
    mid = len(srt) // 2
    median = srt[mid] if len(srt) % 2 else (srt[mid - 1] + srt[mid]) / 2.0
    return {
        "n": len(nets), "net": total, "avg": total / len(nets),
        "top3_share": (sum(srt[:3]) / total * 100.0) if total > 0 else None,
        "avg_risk": (sum(risks) / len(risks)) if risks else None,
        "median": median,
    }


def _swap_considerations(key, it, decay, now, ov=None):
    """Überlegungen zur Karte: Risiko-Änderung, Gegenlicht, Erwartung, Klumpenrisiko."""
    out = []
    parts = str(key).split(":")
    if len(parts) < 5 or parts[0] != "swap":
        return out
    bot, slot_id = parts[1], parts[2]
    old_sid = int(parts[3]) if parts[3].isdigit() else None
    new_sid = int(parts[4]) if parts[4].isdigit() else None
    rot = _read_jsonl(ROTATION_LOG)

    cfg = _slot_cfg(bot, slot_id)
    cur_risk = cfg.get("risk_pct")
    acct = str(cfg.get("account_id") or _bot_account_id(bot) or "")
    bal = _account_balance(ov, acct)

    new_risk, risk_src = None, ""
    if new_sid is not None:
        for r in reversed(rot):
            if not isinstance(r, dict):
                continue
            if str(r.get("bot")) != bot or str(r.get("slot_id")) != slot_id:
                continue
            if r.get("holder_before") is not None and str(r.get("holder_before")) != str(old_sid):
                continue
            if r.get("action") in ("apply_refused", "would_swap") and r.get("risk_pct") is not None:
                new_risk = r.get("risk_pct")
                risk_src = str(r.get("risk_source") or "")
                break
        if new_risk is None:
            tree = _read_json(FX_CONFIG / f"lab{new_sid}_tree.json", {})
            if isinstance(tree, dict) and tree.get("risk_pct") is not None:
                new_risk, risk_src = tree.get("risk_pct"), "tree"

    if cur_risk is not None and new_risk is not None:
        try:
            cr, nr = float(cur_risk), float(new_risk)
        except (TypeError, ValueError):
            cr = nr = None
        if cr is not None and nr is not None and abs(nr - cr) >= 0.25:
            txt = f"Achtung Risiko: Der Tausch würde {_num(cr, 1)} % → {_num(nr, 1)} % je Trade setzen"
            if bal:
                txt += (f" (≈{_eur0(bal * cr / 100)} → ≈{_eur0(bal * nr / 100)} Risiko je Trade"
                        f" auf {_eur0(bal)} Konto)")
            src = "Strategie-Baum" if risk_src == "tree" else "Rotation"
            out.append(txt + f" — laut {src}. Beim Freigeben bitte entscheiden, welches Risiko gilt.")

    if old_sid is not None:
        drow = _decay_row(old_sid, bot, decay)
        lv = (drow or {}).get("live") if isinstance(drow, dict) else {}
        lv = lv if isinstance(lv, dict) else {}
        w56, w28 = lv.get("56") or {}, lv.get("28") or {}
        try:
            if float(w56.get("net_sum") or 0) < 0 < float(w28.get("net_sum") or 0):
                txt = (f"Gegenlicht: die letzten 28 Tage von #{old_sid} waren "
                       f"{_eur2(w28.get('net_sum'))} ({int(w28.get('n') or 0)} Trades")
                if w28.get("pf") is not None:
                    txt += f", Gewinnfaktor {_num(w28.get('pf'))}"
                txt += (f") — der Verlust im 56-Tage-Fenster ist der schlechtere Zeitraum; "
                        f"{int(w56.get('n') or 0)} Live-Trades sind statistisch dünn.")
                out.append(txt)
        except (TypeError, ValueError):
            pass

    cand = {}
    for r in reversed(rot):
        if isinstance(r, dict) and r.get("action") == "would_swap" and str(r.get("bot")) == bot \
                and str(r.get("slot_id")) == slot_id and str(r.get("holder_after_would")) == str(new_sid):
            cand = r.get("candidate") or {}
            break
    st = _shadow_sid_stats(new_sid) if new_sid is not None else None
    c_ept = cand.get("eur_per_trade") if isinstance(cand, dict) else None
    if c_ept is not None and st and st.get("avg_risk") and bal and cur_risk is not None:
        try:
            ept, ar = float(c_ept), float(st["avg_risk"])
            r_now = float(bal) * float(cur_risk) / 100.0
            if ept > 0 and ar > 0 and r_now > 0:
                scaled = ept * r_now / ar
                if abs(scaled - ept) / ept >= 0.2:
                    out.append(
                        f"{_num(ept)} € je Trade sind die Shadow-Erwartung bei ≈{_num(ar)} € Risiko; "
                        f"mit {_num(float(cur_risk), 1)} % auf {_eur0(bal)} (≈{_eur0(r_now)}) "
                        f"wären ≈{_num(scaled)} € je Trade realistisch."
                    )
        except (TypeError, ValueError):
            pass
    if st and st.get("top3_share") is not None and st.get("n"):
        try:
            if float(st["top3_share"]) >= 50:
                txt = (f"Kandidat #{new_sid}: {st['n']} Shadow-Trades, "
                       f"{_num(st['top3_share'], 0)} % des Gewinns kommen aus den 3 besten — "
                       "die Erwartung hängt an wenigen großen Gewinnern")
                if st.get("median") is not None:
                    txt += f" (Median-Trade {_eur2(st['median'])})"
                out.append(txt + ".")
        except (TypeError, ValueError):
            pass
    return out


def _decision_card(key, it, decay, now, ov=None):
    title = str(it.get("title") or key)
    kind = str(it.get("kind") or "")
    reason = " ".join(str(it.get("reason") or "").split())
    bot = title.split("/")[0] if "/" in title else ""
    m = re.search(r"Halter #(\d+) → #(\d+|None)", title)
    old_sid = int(m.group(1)) if m else None
    new_sid = m.group(2) if m else None

    if kind == "Live-Swap" and old_sid is not None:
        if new_sid in (None, "None"):
            headline = f"{bot}: Halter #{old_sid} entfernen?"
        else:
            headline = f"{bot}: Halter #{old_sid} durch #{new_sid} ersetzen?"
    else:
        headline = title

    cand = re.search(r"Kandidat #(\d+)", reason)
    score = re.search(r"Score\s+([\d.]+)", reason)
    ept = re.search(r"([\d.]+)€/Trade", reason)
    nt = re.search(r"\bn=(\d+)", reason)

    evidence = []
    if cand:
        c = f"Kandidat #{cand.group(1)}"
        if ept:
            c += f" bringt laut Prüfung {_num(ept.group(1))} € pro Trade"
        if nt:
            c += f" ({nt.group(1)} Trades)"
        if score:
            c += f" · Wertung {_num(float(score.group(1)))}"
        evidence.append(c)

    if old_sid is not None:
        drow = _decay_row(old_sid, bot, decay)
        ev = _decay_evidence(drow)
        if ev:
            evidence.append(f"Der jetzige Halter #{old_sid}: {ev}.")

    why = ("Der automatische Platztausch würde hier greifen — auf dem Konto liegt "
           "aber Echtgeld, deshalb stoppt das System vor dem letzten Schritt."
           if kind == "Live-Swap" else reason or "Das System wartet auf deine Freigabe.")

    impact = ""
    if ept:
        impact = f"Erwartung: {_num(ept.group(1))} € pro Trade" + (
            f" ({nt.group(1)} Trades in der Prüfung)." if nt else ".")

    if_nothing = (f"#{old_sid} bleibt im Platz." if old_sid else "nichts ändert sich.")

    due_on = it.get("due_on")
    dleft = _days_until(due_on, now) if due_on else None
    deadline = ""
    if dleft is not None:
        try:
            d_ = datetime.fromisoformat(str(due_on)).date()
            dm = d_.strftime("%d.%m.")
        except ValueError:
            dm = str(due_on)
        if dleft < 0:
            deadline = f"überfällig seit {abs(dleft)} Tagen"
        elif dleft == 0:
            deadline = "heute fällig"
        else:
            deadline = f"noch {dleft} Tage (bis {dm})"

    topic = _topic_for(key, it)
    hint = (f"Antworte im Chat: „{topic}: A“ oder „{topic}: B“."
            if topic else "Antworte im Chat mit A oder B.")
    considerations = (_swap_considerations(key, it, decay, now, ov)
                      if kind == "Live-Swap" else [])
    return {
        "key": key,
        "topic": topic,
        "kind": kind or "Entscheidung",
        "tag": "Echtgeld-Freigabe" if it.get("cls") == "live" or kind == "Live-Swap" else (kind or "Freigabe"),
        "headline": headline,
        "age_days": it.get("age_days"),
        "age_text": (f"liegt seit {it.get('age_days')} Tagen bei dir"
                     if isinstance(it.get("age_days"), int) else ""),
        "why": why,
        "evidence": evidence,
        "considerations": considerations,
        "impact": impact,
        "if_nothing": if_nothing,
        "options": ["A · Ja, freigeben (Empfehlung)", "B · Nein, ablehnen"],
        "recommended": "A",
        "answer_hint": hint,
        "deadline": deadline,
        "due_on": due_on,
    }


def collect_decisions(ledger, decay, now, ov=None):
    items = ledger.get("items") or {}
    cards = []
    for key, it in items.items():
        if not isinstance(it, dict):
            continue
        if it.get("status") != "open":
            continue
        if str(it.get("owner") or "").strip().lower() not in ("michael", "user"):
            continue
        cards.append(_decision_card(key, it, decay, now, ov))
    cards.sort(key=lambda c: (-(c.get("age_days") or 0), c["key"]))
    return cards


# ── Automatik (letzte 7 Tage) ───────────────────────────────────────────────

def _rotation_summary(rotation_log, now):
    cut = now.timestamp() - WINDOW_DAYS * 86400
    c = Counter()
    fill_bots, demote_bots = [], []
    for e in rotation_log:
        if not isinstance(e, dict):
            continue
        ts = _parse_ts(e.get("ts"))
        if ts is None or ts < cut:
            continue
        a = str(e.get("action") or "")
        c[a] += 1
        if a == "applied":
            b = e.get("bot")
            if b and b not in fill_bots:
                fill_bots.append(b)
        elif a == "demote":
            b = e.get("bot")
            if b and b not in demote_bots:
                demote_bots.append(b)
    parts = []
    if fill_bots:
        parts.append(f"{len(fill_bots)} Platz neu besetzt ({', '.join(fill_bots)})")
    if demote_bots:
        parts.append(f"{len(demote_bots)} Strategie herabgestuft ({', '.join(demote_bots)})")
    if c.get("challenge_start"):
        parts.append(f"{c['challenge_start']} Platz-Wettbewerb gestartet")
    cc = c.get("challenge_fail", 0) + c.get("challenge_extend", 0)
    if cc:
        parts.append(f"{cc} Platz-Prüfung entschieden/verlängert")
    return " · ".join(parts) if parts else "keine Platz-Änderung nötig"


def _shadow_added(now):
    st = _read_json(SHADOW_STATE, {})
    starts = st.get("start_date") if isinstance(st, dict) else {}
    if not isinstance(starts, dict):
        starts = {}
    n = 0
    for v in starts.values():
        ts = _parse_ts(v)
        if ts is not None and ts >= now.timestamp() - WINDOW_DAYS * 86400:
            n += 1
    sel = _read_json(SELECTED, [])
    active = len(sel) if isinstance(sel, list) else 0
    return n, active


def _latest_applied(sb):
    files = sorted(sb.glob("applied_2026-W*.json"))
    best = None
    for f in files:
        d = _read_json(f, {})
        if not isinstance(d, dict):
            continue
        ts = _parse_ts(d.get("applied_at"))
        if best is None or (ts or 0) > (best[0] or 0):
            best = (ts or 0, d, f)
    return best[1] if best else {}


def build_auto(ov, sup, now):
    items = []

    rot = _rotation_summary(_read_jsonl(ROTATION_LOG), now)
    items.append({"icon": "🔁", "label": "Demo-Plätze", "text": rot, "tone": "ok"})

    added7, active = _shadow_added(now)
    if added7 or active:
        txt = (f"{added7} Strategien neu in die Prüfung aufgenommen · {active} aktiv"
               if added7 else f"{active} Strategien aktiv")
        items.append({"icon": "🧪", "label": "Shadow", "text": txt, "tone": "ok"})

    s7 = ((ov.get("lab") or {}).get("strategies_7d") or {})
    total7 = int(s7.get("total") or 0)
    tiers = s7.get("by_tier") or {}
    a7 = int(tiers.get("A") or 0)
    if total7:
        txt = f"{total7} Strategien fertig geprüft"
        if a7:
            txt += f" — {a7} davon in der besten Stufe"
        items.append({"icon": "🏭", "label": "Strategie-Fabrik", "text": txt, "tone": "ok"})

    g = ((ov.get("gates") or {}).get("blocks_7d") or {})
    total_blocks = int(g.get("total") or 0)
    if total_blocks:
        bg = g.get("by_gate") or {}
        parts = []
        if bg.get("event_post"):
            parts.append(f"{int(bg['event_post'])} rund um Termine")
        if bg.get("release"):
            parts.append(f"{int(bg['release'])} in Release-Fenstern")
        txt = f"{total_blocks} geplante Einstiege zurückgehalten"
        if parts:
            txt += " — " + ", ".join(parts)
        items.append({"icon": "🛡️", "label": "Schutz", "text": txt, "tone": "ok"})

    ap = _latest_applied(SB)
    if ap:
        n_new = len(ap.get("seeds_new") or [])
        n_watch = len(ap.get("watches_added") or [])
        n_changed = len(ap.get("changed") or [])
        stamp = _bz(ap.get("applied_at"))[:10] if ap.get("applied_at") else ""
        bits = []
        if n_new:
            bits.append(f"{n_new} neue Idee" + ("n" if n_new != 1 else ""))
        if n_watch:
            bits.append(f"{n_watch} neue Beobachtung" + ("en" if n_watch != 1 else ""))
        if n_changed:
            bits.append(f"{n_changed} Änderungen")
        if bits:
            items.append({"icon": "🗳️", "label": "Wochen-Board",
                          "text": f"Beschluss vom {stamp}: " + ", ".join(bits) + " — automatisch übernommen",
                          "tone": "ok"})

    next_run = sup.get("next_board_run")
    next_text = ""
    if next_run:
        try:
            d = datetime.fromisoformat(next_run.replace("Z", "+00:00")).astimezone(BERLIN)
            wd = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag",
                  "Samstag", "Sonntag"][d.weekday()]
            next_text = f"{wd}, {d.strftime('%d.%m. %H:%M')} — Wochen-Board"
        except Exception:
            next_text = str(next_run)

    return {"window_days": WINDOW_DAYS, "items": items, "next_step": next_text}


# ── Beobachten (kein Handeln noetig) ────────────────────────────────────────

def build_watch(ov, decisions, now):
    watch = []
    comps = ((ov.get("verdict") or {}).get("components") or {})
    decay = ((ov.get("shadow") or {}).get("decay") or {})
    counts = decay.get("counts") or {}
    rows = decay.get("rows") or []
    decision_sids = set()
    for c in decisions:
        m = re.search(r"Halter #(\d+)", c.get("headline") or "")
        if m:
            decision_sids.add(int(m.group(1)))
    demo_flagged = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        if r.get("status") not in ("tableau", "demote"):
            continue
        if r.get("sid") in decision_sids:
            continue
        if r.get("is_live"):
            continue
        b = r.get("bot")
        if b and b not in demo_flagged:
            demo_flagged.append(b)
    if demo_flagged:
        n = sum(1 for r in rows if isinstance(r, dict) and r.get("status") in ("tableau", "demote")
                and not r.get("is_live") and r.get("sid") not in decision_sids)
        watch.append({
            "icon": "📉", "component": "shadow",
            "text": f"Verschleiß-Prüfung: {n} Demo-Strategien ({', '.join(demo_flagged)}) "
                    f"stehen auf ‚herabstufen‘ — kein Echtgeld betroffen."})

    tca = (((ov.get("execution_guard") or {}).get("tca")) or {})
    p90 = tca.get("p90_bps")
    if isinstance(p90, (int, float)) and p90 > 2.0:
        watch.append({
            "icon": "⚡", "component": "demo_live",
            "text": f"Ausführungsqualität liegt leicht über der Zielschwelle "
                    f"(schlechteste 10 % bei {_num(p90)} Basispunkten)."})

    risk = comps.get("risk") or {}
    if risk.get("status") == "yellow":
        why = risk.get("why") or []
        n_bots = len({w.split(":")[0] for w in why if isinstance(w, str) and ":" in w})
        if n_bots:
            txt = (f"Risiko: kein Bot gesperrt; {n_bots} "
                   + ("Bot" if n_bots == 1 else "Bots")
                   + " mit Abstand zum Höchststand — handelbar, nur im Blick.")
        else:
            txt = "Risiko: Warnstufe aktiv, aber kein Bot gesperrt — handelbar."
        watch.append({"icon": "📊", "component": "risk", "text": txt})
    return watch[:4]


# ── Gesamtstatus ────────────────────────────────────────────────────────────

def build_status(ov, sup, decisions, auto, now):
    comps = ((ov.get("verdict") or {}).get("components") or {})
    live = ov.get("live") or {}
    accounts = live.get("accounts") or []
    k = live.get("kpis") or {}
    live_sum = sum(float(a.get("balance") or 0) for a in accounts if isinstance(a, dict))
    live_open = sum(int(a.get("open_count") or 0) for a in accounts if isinstance(a, dict))
    demo = float(k.get("equity_demo") or 0)
    demo_open = int(k.get("open_positions") or 0) - live_open
    lab_st = (comps.get("lab") or {}).get("status") or ""
    data_st = (comps.get("data") or {}).get("status") or ""
    risk_metrics = (comps.get("risk") or {}).get("metrics") or {}
    blocked_bots = int(risk_metrics.get("blocked_bots") or 0)
    ops_red = (lab_st == "red" or data_st == "red" or blocked_bots > 0)

    if ops_red:
        level = "red"
        if data_st == "red":
            headline = "Störung: Datenlage ist nicht frisch"
        elif lab_st == "red":
            headline = "Störung: Strategie-Fabrik steht"
        else:
            headline = "Störung: mindestens ein Bot ist gesperrt"
    elif decisions:
        level = "yellow"
        headline = ("Alles läuft — eine Entscheidung wartet auf dich."
                    if len(decisions) == 1 else
                    f"Alles läuft — {len(decisions)} Entscheidungen warten auf dich.")
    else:
        level = "green"
        headline = "Alles läuft — nichts zu tun für dich."

    summary = ("Der Betrieb läuft automatisch: Daten frisch, Strategie-Fabrik im Takt, "
               "kein Bot gesperrt.")
    if decisions:
        summary += " Für den Echtgeld-Schritt braucht das System einmal deine Freigabe."
    elif auto.get("next_step"):
        summary += f" Nächster automatischer Schritt: {auto['next_step']}."

    facts = [
        {"label": "Echtgeld", "value": _eur0(live_sum),
         "detail": f"{len(accounts)} Konten · {live_open} offene Positionen",
         "state": "ok"},
        {"label": "Demo", "value": _eur0(demo),
         "detail": f"{demo_open} offene Positionen", "state": "ok"},
        {"label": "Betrieb", "value": "läuft" if not ops_red else "prüfen",
         "detail": ("Daten frisch · Fabrik im Takt" if not ops_red else "siehe Details"),
         "state": "ok" if not ops_red else "err"},
    ]
    return {"level": level, "headline": headline, "summary": summary, "facts": facts}


AUTONOMY = {
    "automatic": [
        "Demo-Plätze: Rotation tauscht, besetzt und prüft nach festen Regeln",
        "Shadow: Aufnahme, Herabstufung und Entfernung nach Qualitätsregeln",
        "Strategie-Fabrik: Ideen, Backtests, Qualitätsprüfung, Reparaturen",
        "Schutz: Termin-, Release-, Risiko- und Ausführungs-Schutz",
        "Wochen-Board: übernimmt neue Ideen und Beobachtungen",
    ],
    "yours": [
        "Echtgeld-Tausche und Änderungen an Live-Plätzen",
        "Live schalten (Arming) und Live-Regeln ändern",
    ],
}


def build_doc(now=None):
    now = now or NOW
    ov = _read_json(OVERVIEW, {})
    sup = _read_json(SUPERVISOR, {})
    ledger = _read_json(LEDGER, {})
    decay = _read_json(DECAY, {})
    decisions = collect_decisions(ledger, decay, now, ov)
    auto = build_auto(ov, sup, now)
    watch = build_watch(ov, decisions, now)
    status = build_status(ov, sup, decisions, auto, now)
    raw_verdict = ((ov.get("verdict") or {}).get("overall") or {})
    doc = {
        "schema": "lage_v1",
        "generated_at_utc": _iso(now),
        "generated_at_bz": now.astimezone(BERLIN).strftime("%d.%m.%Y %H:%M"),
        "status": status,
        "decisions": decisions,
        "auto": auto,
        "autonomy": AUTONOMY,
        "watch": watch,
        "overview_verdict": {
            "status": raw_verdict.get("status"),
            "headline": raw_verdict.get("headline"),
            "why": raw_verdict.get("why") or [],
        },
    }
    return doc


def main():
    doc = build_doc()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, OUT)
    if "--print-keys" in sys.argv:
        print(json.dumps({k: type(v).__name__ for k, v in doc.items()}, indent=1))
    print(f"OK {OUT} ({OUT.stat().st_size} bytes) level={doc['status']['level']} "
          f"decisions={len(doc['decisions'])} auto={len(doc['auto']['items'])} "
          f"watch={len(doc['watch'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
