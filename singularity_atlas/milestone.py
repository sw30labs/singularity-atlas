"""Singularity milestone latch (ADR 0016, rule revised by ADR 0017).

The live Singularity Index (scoring.compute_si, ADR 0006) is a fresh 24 h reading and
is left exactly as it is. Beside it we keep a *milestone*: the highest epoch gate
(34 / 67 / 100) a complete UTC day's median SI has reached on healthy, broad data.
Once latched it stays, with its first-latched UTC date, and only rises.

A gate g latches on the FIRST complete UTC day (ADR 0017: no multi-day confirmation
window) where
    - the day's value (the MEDIAN of that day's SI snapshots) is >= g,
    - at least MIN_VECTORS_ABOVE_FLOOR of the 8 vectors have a daily-median score
      >= VECTOR_FLOOR (no single-vector spikes),
    - the day is not thin: the median n_stories_24h is >= MIN_STORIES_MEDIAN,
    - feeds were healthy: >= MIN_SNAPSHOTS_PER_DAY snapshots that day (the ingest ran
      at least half the day) and, where feed observations exist, the median share of
      configured feeds fetching OK is >= FEED_OK_MIN.

The ledger (data/si_milestones.jsonl) is append-only. Records:
    latch         a gate latched (formula version, the qualifying day, evidence hash)
    unlatch       explicit, logged: reason code + evidence + actor + timestamp
    review_open   feeds unhealthy / SI history stale: milestone shown "under review"
    review_close  health back; the milestone is "confirmed" again
A quiet day never un-latches anything; a failing feed only opens a review.
data/si_latch_state.json is a rebuildable cache (derived view + feed observations).

CLI:
    uv run python -m singularity_atlas.milestone status
    uv run python -m singularity_atlas.milestone sync     # update from data/ files, print view
    uv run python -m singularity_atlas.milestone replay [--history PATH] [--write]
    uv run python -m singularity_atlas.milestone unlatch --gate 67 --reason falsified \
        --evidence "..." --actor "Nicolas Cravino"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

GATES = (34, 67, 100)
CONFIRM_DAYS = 1                    # ADR 0017: first qualifying day latches (no streak)
VECTOR_FLOOR = 20.0
MIN_VECTORS_ABOVE_FLOOR = 4
MIN_SNAPSHOTS_PER_DAY = 48          # 96 at the 15-min cadence; >= half a day of ingest
MIN_STORIES_MEDIAN = 30             # below this the 24 h window is a thin news day
FEED_OK_MIN = 0.75                  # share of configured feeds fetching OK
FEED_FRESH_H = 2                    # a feed's last fetch must be this recent to count
REVIEW_STALE_H = 6                  # no SI snapshot for this long -> under review
LATCH_RULE_VERSION = "peak-1"
UNLATCH_REASONS = ("falsified", "source_gone", "metric_superseded", "operator_judgment")
ACTOR = "atlas-latch"
_INCREMENTAL_ROWS = 1500            # ~15 days at the 15-min cadence


def thresholds() -> dict:
    return {
        "gates": list(GATES), "confirm_days": CONFIRM_DAYS, "day_value": "median",
        "vector_floor": VECTOR_FLOOR, "min_vectors_above_floor": MIN_VECTORS_ABOVE_FLOOR,
        "min_snapshots_per_day": MIN_SNAPSHOTS_PER_DAY, "min_stories_median": MIN_STORIES_MEDIAN,
        "feed_ok_min": FEED_OK_MIN, "rule": LATCH_RULE_VERSION,
    }


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def formula_version() -> str:
    """Identifies the SI formula the evidence was scored with (ADR 0006 constants)."""
    from . import scoring
    spec = {"K_HALF": scoring.K_HALF, "CONVERGENCE_BONUS": scoring.CONVERGENCE_BONUS,
            "bonus_cap": 6, "window_h": 24,
            "weights": {v: m["weight"] for v, m in config.VECTORS.items()}}
    return "si-1+" + _sha(_canon(spec))[:12]


def snapshot_hash(snap: dict) -> str:
    return _sha(_canon(snap))


def _utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def gate_name(g: int) -> str:
    if g >= 100:
        return "Singularity · 100/100"
    return config.EPOCHS[1 if g < 67 else 2]["name"]


# ---------------------------------------------------------------------------
# Feed health
# ---------------------------------------------------------------------------

def feed_ok_fraction(health: dict, now: datetime | None = None) -> float:
    """Share of configured feeds whose last fetch was OK and recent."""
    now = now or datetime.now(timezone.utc)
    ids = [f["id"] for f in config.FEEDS]
    if not ids:
        return 0.0
    ok = 0
    for fid in ids:
        h = (health or {}).get(fid) or {}
        try:
            fresh = now - _utc(h["last_fetch"]) <= timedelta(hours=FEED_FRESH_H)
        except (KeyError, TypeError, ValueError):
            fresh = False
        ok += bool(h.get("ok")) and fresh
    return ok / len(ids)


# ---------------------------------------------------------------------------
# Day summaries (pure)
# ---------------------------------------------------------------------------

def summarize_days(history: list[dict], feed_obs: dict | None = None,
                   now: datetime | None = None) -> list[dict]:
    """One summary per COMPLETE UTC day (today is excluded), oldest first."""
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(timezone.utc).date().isoformat()
    by_day: dict[str, list[dict]] = {}
    for s in history:
        try:
            d = _utc(s["ts"]).date().isoformat()
            float(s["si"])
        except (KeyError, TypeError, ValueError):
            continue
        if d < today:
            by_day.setdefault(d, []).append(s)
    out = []
    for d in sorted(by_day):
        snaps = sorted(by_day[d], key=lambda s: s["ts"])
        vec_med = {}
        for v in config.VECTOR_NAMES:
            xs = [float(s["vectors"][v]["score"]) for s in snaps
                  if isinstance((s.get("vectors") or {}).get(v), dict)]
            vec_med[v] = round(statistics.median(xs), 1) if xs else 0.0
        above = sum(1 for x in vec_med.values() if x >= VECTOR_FLOOR)
        stories = statistics.median([int(s.get("n_stories_24h") or 0) for s in snaps])
        obs = (feed_obs or {}).get(d) or []
        covered = len(snaps) >= MIN_SNAPSHOTS_PER_DAY
        if obs:
            feed_src, feed_med = "observed", round(statistics.median(obs), 3)
            feeds_ok = covered and feed_med >= FEED_OK_MIN
        else:   # history has no per-snapshot feed status: coverage is the proxy
            feed_src, feed_med = "coverage_proxy", None
            feeds_ok = covered
        reasons = []
        if not covered:
            reasons.append(f"coverage {len(snaps)}<{MIN_SNAPSHOTS_PER_DAY}")
        if obs and feed_med < FEED_OK_MIN:
            reasons.append(f"feeds ok {feed_med}<{FEED_OK_MIN}")
        if stories < MIN_STORIES_MEDIAN:
            reasons.append(f"thin: stories {stories}<{MIN_STORIES_MEDIAN}")
        if above < MIN_VECTORS_ABOVE_FLOOR:
            reasons.append(f"thin: vectors>={VECTOR_FLOOR:g} {above}<{MIN_VECTORS_ABOVE_FLOOR}")
        hashes = [snapshot_hash(s) for s in snaps]
        out.append({
            "day": d, "n_snapshots": len(snaps),
            "si_median": round(statistics.median(float(s["si"]) for s in snaps), 2),
            "si_max": max(float(s["si"]) for s in snaps),
            "vectors_median": vec_med, "vectors_above_floor": above,
            "stories_median": stories, "feed_source": feed_src, "feed_ok_median": feed_med,
            "healthy": feeds_ok, "thin": stories < MIN_STORIES_MEDIAN or above < MIN_VECTORS_ABOVE_FLOOR,
            "blockers": reasons, "evidence_hash": _sha("".join(hashes)),
            "first_ts": snaps[0]["ts"], "last_ts": snaps[-1]["ts"],
        })
    return out


def day_qualifies(day: dict, gate: int) -> bool:
    return day["healthy"] and not day["thin"] and day["si_median"] >= gate


def find_confirmation(days: list[dict], gate: int, after: str | None = None) -> list[dict] | None:
    """First complete UTC day that qualifies for the gate (single-day rule, days > after)."""
    for d in days:
        if after and d["day"] <= after:
            continue
        if day_qualifies(d, gate):
            return [d]
    return None


# ---------------------------------------------------------------------------
# Ledger fold + evaluation (pure)
# ---------------------------------------------------------------------------

def fold(events: list[dict]) -> dict:
    """Current milestone, derived only from the append-only ledger."""
    gates: dict[int, dict] = {g: {"gate": g, "status": "none"} for g in GATES}
    review = {"open": False}
    for e in events:
        kind, g = e.get("event"), e.get("gate")
        if kind == "latch" and g in gates:
            gates[g] = {"gate": g, "status": "latched", "first_confirmed": e["first_confirmed"],
                        "streak_start": e.get("streak_start"), "formula_version": e.get("formula_version"),
                        "evidence_hash": (e.get("evidence") or {}).get("hash"), "latched_at": e.get("ts"),
                        "id": e.get("id")}
        elif kind == "unlatch" and g in gates and gates[g]["status"] == "latched":
            gates[g] = {"gate": g, "status": "unlatched", "reason": e.get("reason"),
                        "unlatched_at": e.get("ts"), "unlatched_day": _utc(e["ts"]).date().isoformat(),
                        "previous_first_confirmed": gates[g].get("first_confirmed")}
        elif kind == "review_open":
            review = {"open": True, "since": e.get("ts"), "why": e.get("why")}
        elif kind == "review_close":
            review = {"open": False, "closed": e.get("ts")}
    latched = [g for g in GATES if gates[g]["status"] == "latched"]
    top = max(latched) if latched else None
    return {
        "gate": top,
        "name": gate_name(top) if top else None,
        "first_confirmed": gates[top]["first_confirmed"] if top else None,
        "status": "none" if top is None else ("under_review" if review["open"] else "confirmed"),
        "formula_version": gates[top]["formula_version"] if top else None,
        "evidence_hash": gates[top]["evidence_hash"] if top else None,
        "gates": [gates[g] for g in GATES],
        "review": review,
        "n_events": len(events),
    }


def evaluate(events: list[dict], days: list[dict], now: datetime, mode: str = "live") -> list[dict]:
    """New latch events implied by `days` that the ledger doesn't already hold. Idempotent."""
    cur = fold(events)
    seen = {e.get("id") for e in events}
    fv = formula_version()
    new: list[dict] = []
    for gs in cur["gates"]:
        g = gs["gate"]
        if gs["status"] == "latched":
            continue
        qualifying = find_confirmation(days, g, after=gs.get("unlatched_day"))
        if not qualifying:
            continue
        first = qualifying[-1]["day"]
        eid = _sha(_canon({"event": "latch", "gate": g, "first_confirmed": first, "fv": fv}))[:16]
        if eid in seen:
            continue
        ev_days = [{k: d[k] for k in ("day", "n_snapshots", "si_median", "vectors_above_floor",
                                      "stories_median", "feed_source", "feed_ok_median",
                                      "evidence_hash", "first_ts", "last_ts")} for d in qualifying]
        new.append({
            "id": eid, "event": "latch", "gate": g, "name": gate_name(g),
            "first_confirmed": first, "streak_start": qualifying[0]["day"],
            "formula_version": fv, "rule": thresholds(), "mode": mode,
            "evidence": {"days": ev_days, "hash": _sha("".join(d["evidence_hash"] for d in qualifying))},
            "actor": ACTOR, "ts": now.isoformat(),
        })
        seen.add(eid)
    return new


def review_transition(state: dict, history: list[dict], feed_frac: float | None,
                      now: datetime) -> dict | None:
    """review_open / review_close event if health changed while a gate is latched."""
    if state["gate"] is None:
        return None
    why = []
    if feed_frac is not None and feed_frac < FEED_OK_MIN:
        why.append(f"feeds ok {feed_frac:.2f}<{FEED_OK_MIN}")
    last = max((h.get("ts", "") for h in history), default="")
    if not last or now - _utc(last) > timedelta(hours=REVIEW_STALE_H):
        why.append(f"no SI snapshot in {REVIEW_STALE_H}h")
    is_open = state["review"]["open"]
    if why and not is_open:
        return {"event": "review_open", "why": why, "actor": ACTOR, "ts": now.isoformat()}
    if not why and is_open:
        return {"event": "review_close", "actor": ACTOR, "ts": now.isoformat()}
    return None


def make_unlatch(events: list[dict], gate: int, reason: str, evidence: str, actor: str,
                 now: datetime | None = None) -> dict:
    """Validated unlatch record. The ONLY way a confirmed gate goes away."""
    if reason not in UNLATCH_REASONS:
        raise ValueError(f"reason must be one of {UNLATCH_REASONS}")
    if not (evidence or "").strip():
        raise ValueError("evidence is required")
    if not (actor or "").strip():
        raise ValueError("actor is required")
    g = next((x for x in fold(events)["gates"] if x["gate"] == gate), None)
    if g is None or g["status"] != "latched":
        raise ValueError(f"gate {gate} is not latched")
    now = now or datetime.now(timezone.utc)
    return {"event": "unlatch", "gate": gate, "reason": reason, "evidence": evidence.strip(),
            "actor": actor.strip(), "ts": now.isoformat(), "unlatches": g.get("id")}


def public_view(state: dict) -> dict:
    """Small, publishable milestone payload (no ledger internals)."""
    return {
        "gate": state.get("gate"), "name": state.get("name"),
        "first_confirmed": state.get("first_confirmed"), "status": state.get("status") or "none",
        "formula_version": state.get("formula_version"), "evidence_hash": state.get("evidence_hash"),
        "gates": [{"gate": g["gate"], "status": g["status"], "first_confirmed": g.get("first_confirmed")}
                  for g in state.get("gates") or []],
        "rule": thresholds(),
    }


# ---------------------------------------------------------------------------
# I/O (via store) — live update, current view, unlatch
# ---------------------------------------------------------------------------

def update_live(feed_health: dict | None = None, now: datetime | None = None) -> dict:
    """Called after each SI append. Never touches si_history; only appends to the ledger."""
    from . import store
    now = now or datetime.now(timezone.utc)
    cache = store.load_latch_state()
    obs: dict = cache.get("feed_obs") or {}
    frac = None
    if feed_health is not None:
        frac = round(feed_ok_fraction(feed_health, now), 3)
        obs.setdefault(now.date().isoformat(), []).append(frac)
    cutoff = (now.date() - timedelta(days=14)).isoformat()
    obs = {d: v for d, v in obs.items() if d >= cutoff}
    # First run scans the whole history once (backfill); afterwards a recent window.
    limit = _INCREMENTAL_ROWS if cache.get("backfilled") else 10 ** 9
    history = store.si_history(limit=limit)
    days = summarize_days(history, obs, now)
    events = store.milestone_events()
    new = evaluate(events, days, now, mode="live" if cache.get("backfilled") else "backfill")
    events = events + new
    rv = review_transition(fold(events), history, frac, now)
    if rv:
        new.append(rv)
        events.append(rv)
    if new:
        store.append_milestone_events(new)
    state = fold(events)
    store.save_latch_state({"updated_at": now.isoformat(), "backfilled": True,
                            "formula_version": formula_version(), "rule": thresholds(),
                            "derived": state, "feed_obs": obs,
                            "recent_days": [{k: v for k, v in d.items() if k != "vectors_median"}
                                            for d in days[-7:]]})
    return state


def current() -> dict:
    """Public view, derived from the ledger (the cache is not trusted for the answer)."""
    from . import store
    return public_view(fold(store.milestone_events()))


def unlatch(gate: int, reason: str, evidence: str, actor: str, now: datetime | None = None) -> dict:
    from . import store
    events = store.milestone_events()
    ev = make_unlatch(events, gate, reason, evidence, actor, now)
    store.append_milestone_events([ev])
    cache = store.load_latch_state()
    cache["derived"] = fold(events + [ev])
    store.save_latch_state(cache)
    return ev


def peak_daily_median(history: list[dict] | None = None,
                      now: datetime | None = None) -> dict | None:
    """Highest complete-UTC-day median SI in history (the ADR 0018 index floor)."""
    now = now or datetime.now(timezone.utc)
    if history is None:
        history = _read_history(config.SI_HISTORY_FILE)
    days = summarize_days(history, None, now)
    best = max(days, key=lambda d: d["si_median"], default=None)
    return {"si": best["si_median"], "day": best["day"]} if best else None


def _read_history(path: Path) -> list[dict]:
    hist = []
    try:
        with Path(path).open() as f:
            for line in f:
                try:
                    hist.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return hist


def replay(history_path: Path, now: datetime | None = None) -> dict:
    """Read-only replay of a si_history.jsonl from an empty ledger."""
    now = now or datetime.now(timezone.utc)
    hist = _read_history(history_path)
    days = summarize_days(hist, None, now)
    events = evaluate([], days, now, mode="replay")
    near = {}
    peak = max(days, key=lambda d: d["si_median"], default=None)
    for g in GATES:
        first = next((d for d in days if day_qualifies(d, g)), None)
        near[g] = {"first_qualifying_day": first["day"] if first else None,
                   "first_qualifying_median": first["si_median"] if first else None,
                   "days_median_ge_gate": sum(1 for d in days if d["si_median"] >= g),
                   "days_qualifying": sum(1 for d in days if day_qualifies(d, g))}
    return {"snapshots": len(hist), "days": len(days), "formula_version": formula_version(),
            "rule": thresholds(), "events": events, "state": public_view(fold(events)),
            "per_gate": near,
            "peak_daily_median": ({"day": peak["day"], "si_median": peak["si_median"]}
                                  if peak else None),
            "day_table": days}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="singularity_atlas.milestone")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("sync", help="update the latch from data/ files (no backend needed) and print the view")
    rp = sub.add_parser("replay", help="replay a si_history.jsonl (read-only)")
    rp.add_argument("--history", type=Path, default=None)
    rp.add_argument("--write", action="store_true", help="append the replayed latches to the ledger")
    rp.add_argument("--json", action="store_true")
    up = sub.add_parser("unlatch")
    up.add_argument("--gate", type=int, required=True, choices=GATES)
    up.add_argument("--reason", required=True, choices=UNLATCH_REASONS)
    up.add_argument("--evidence", required=True)
    up.add_argument("--actor", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(json.dumps(current(), indent=1))
    elif a.cmd == "sync":
        # Used by the publish script so a backend started before this code existed still
        # gets the milestone (same fallback idea as data/math.json, ADR 0015).
        health = None
        try:
            health = json.loads(config.FEED_HEALTH_FILE.read_text())
        except (OSError, ValueError):
            pass
        update_live(feed_health=health)
        print(json.dumps(current()))
    elif a.cmd == "replay":
        r = replay(a.history or config.SI_HISTORY_FILE)
        if a.write:
            from . import store
            have = store.milestone_events()
            new = [e for e in r["events"] if e["id"] not in {x.get("id") for x in have}]
            if new:
                store.append_milestone_events(new)
            print(f"appended {len(new)} latch event(s)", file=sys.stderr)
        if a.json:
            print(json.dumps(r, indent=1))
        else:
            print(f"{r['snapshots']} snapshots, {r['days']} complete UTC days, {r['formula_version']}")
            peak = r.get("peak_daily_median")
            if peak:
                print(f"peak daily median: {peak['si_median']} on {peak['day']}")
            for g, n in r["per_gate"].items():
                ev = next((e for e in r["events"] if e["gate"] == g), None)
                print(f"gate {g}: " + (f"LATCHED {ev['first_confirmed']} (day median {n['first_qualifying_median']})"
                                       if ev else "not latched")
                      + f"; first qualifying day {n['first_qualifying_day']}"
                      + f"; days median>=gate {n['days_median_ge_gate']}, qualifying {n['days_qualifying']}")
    elif a.cmd == "unlatch":
        print(json.dumps(unlatch(a.gate, a.reason, a.evidence, a.actor), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
