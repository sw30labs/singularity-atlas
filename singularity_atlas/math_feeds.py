"""Math problems solved: three public, no-key feeds -> one compact series file (ADR 0015).

    uv run python -m singularity_atlas.math_feeds        # refresh data/math.json

Sources (inspected 2026-11-29; columns documented in ADR 0015):
  1. teorth/erdosproblems data/statistics_history.csv (Apache-2.0): one row per data commit
     since 2025-08-31. Totals only, no AI attribution. erdosproblems.com is never scraped.
  2. Epoch AI open_problems_data.zip -> open_problems_metadata.csv (CC BY 4.0): per-problem
     solved flag, solver type, solved_date. Prompts are never read or shipped.
  3. Epoch AI benchmark_data.zip -> frontiermath*.csv (CC BY 4.0): per-model scores. Only
     model / org / score / dates / id are kept; the "Logs" column (private bucket URLs) is dropped.

Every plotted point is a real source row; nothing is interpolated, extrapolated or back-filled.
Each point carries its own tooltip fields and source link so the static site needs no backend.
Fetch failures never raise: the last cached copy is used and the source is marked stale, or the
series is left empty with status "temporarily unavailable".
"""

from __future__ import annotations

import csv
import io
import json
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import config

UNAVAILABLE = "temporarily unavailable"
TIMEOUT_S = 30
MAX_BYTES = 20_000_000

ERDOS_CSV_URL = "https://raw.githubusercontent.com/teorth/erdosproblems/main/data/statistics_history.csv"
ERDOS_PAGE = "https://github.com/teorth/erdosproblems/blob/main/data/statistics_history.csv"
ERDOS_COMMIT = "https://github.com/teorth/erdosproblems/commit/"
EPOCH_OPEN_URL = "https://epoch.ai/data/open_problems_data.zip"
EPOCH_OPEN_PAGE = "https://epoch.ai/frontiermath/open-problems"
EPOCH_BENCH_URL = "https://epoch.ai/data/benchmark_data.zip"
EPOCH_BENCH_PAGE = "https://epoch.ai/benchmarks/frontiermath"

SOURCES = {
    "erdos": {
        "feed": "Erdős problems database (teorth/erdosproblems)",
        "url": ERDOS_CSV_URL, "page": ERDOS_PAGE, "license": "Apache-2.0",
        "attribution": "T. Tao et al., erdosproblems database, github.com/teorth/erdosproblems (Apache-2.0)",
    },
    "epoch_open": {
        "feed": "Epoch AI · FrontierMath: Open Problems",
        "url": EPOCH_OPEN_URL, "page": EPOCH_OPEN_PAGE, "license": "CC BY 4.0",
        "attribution": "Epoch AI, ‘FrontierMath: Open Problems’, epoch.ai/frontiermath/open-problems (CC BY 4.0)",
    },
    "frontiermath": {
        "feed": "Epoch AI · Benchmarking hub (FrontierMath)",
        "url": EPOCH_BENCH_URL, "page": EPOCH_BENCH_PAGE, "license": "CC BY 4.0",
        "attribution": "Epoch AI, ‘Capabilities & benchmarking’, epoch.ai/benchmarks (CC BY 4.0)",
    },
}

ERDOS_COLS = ["commit", "date", "total_problems", "lean_formalized", "oeis_linked", "total_solved",
              "proved", "disproved", "solved", "lean_solved", "open"]
EPOCH_OPEN_FILE = "open_problems_metadata.csv"
EPOCH_OPEN_COLS = {"problem_id", "title", "solved", "solved_by_human", "solved_by_ai_and_human", "solved_date"}
FM_COLS = {"Model version", "Best score (across scorers)", "Release date", "Organization", "Started at", "id"}
# file in benchmark_data.zip -> (series id, label, colour, dashed)
FM_FILES = {
    "frontiermath.csv": ("fm_t13_v1", "Tiers 1–3 (v1)", "#7fdbff", True),
    "frontiermath_tiers_1_3_v2.csv": ("fm_t13_v2", "Tiers 1–3 (v2)", "#00e5ff", False),
    "frontiermath_tier_4.csv": ("fm_t4_v1", "Tier 4 (v1)", "#ea80fc", True),
    "frontiermath_tier_4_v2.csv": ("fm_t4_v2", "Tier 4 (v2)", "#d500f9", False),
    "frontiermath_erdos.csv": ("fm_erdos", "FrontierMath: Erdős", "#ffd600", False),
}

CAVEATS = [
    "Erdős counts are database totals with no AI attribution; the Sep 2025 jump is problems being "
    "entered into the new database, not new solutions.",
    "Erdős tracking begins 31 Aug 2025, when the teorth/erdosproblems database started; there is no "
    "earlier machine-readable history and none is inferred.",
    "Epoch open problems: one point per recorded solve (solved_date). The list was published in Mar 2026; "
    "its first recorded solve is the first point.",
    "FrontierMath: a point is plotted only when a model sets a new best score, dated by the model's "
    "release date (evaluation run dates are in each tooltip). v1 and v2 tiers are different problem sets.",
    "Lines are step lines between real points; nothing is interpolated, extrapolated or back-filled.",
]


def _log(msg: str) -> None:
    print(f"math_feeds: {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Fetch with cache (ETag / If-Modified-Since)
# ---------------------------------------------------------------------------

def _http_get(url: str, headers: dict) -> tuple[int, bytes, dict]:
    """GET -> (status, body, headers). 304 comes back as status 304, empty body."""
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT, **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            body = r.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise ValueError(f"response over {MAX_BYTES} bytes")
            return r.status, body, {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return 304, b"", {}
        raise


def fetch_cached(key: str, url: str, cache_dir: Path | None = None) -> tuple[bytes | None, dict]:
    """Return (body, info). info: {ok, stale, error, fetched_at, not_modified}.

    Uses a conditional GET when a cached copy exists; on any failure falls back to the cache."""
    cache_dir = cache_dir or config.MATH_CACHE_DIR
    cache_dir.mkdir(parents=True, exist_ok=True)
    body_f, meta_f = cache_dir / f"{key}.bin", cache_dir / f"{key}.meta.json"
    meta = {}
    if meta_f.exists():
        try:
            meta = json.loads(meta_f.read_text())
        except (OSError, ValueError):
            meta = {}
    cached = body_f.read_bytes() if body_f.exists() else None
    headers = {}
    if cached is not None:
        if meta.get("etag"):
            headers["If-None-Match"] = meta["etag"]
        if meta.get("last_modified"):
            headers["If-Modified-Since"] = meta["last_modified"]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        status, body, h = _http_get(url, headers)
    except Exception as e:  # network, timeout, HTTP error, oversize
        _log(f"{key} fetch failed: {e!r}")
        if cached is not None:
            return cached, {"ok": False, "stale": True, "error": str(e), "fetched_at": meta.get("fetched_at")}
        return None, {"ok": False, "stale": False, "error": str(e), "fetched_at": None}
    if status == 304 and cached is not None:
        meta["checked_at"] = now
        meta_f.write_text(json.dumps(meta))
        return cached, {"ok": True, "stale": False, "error": None, "fetched_at": meta.get("fetched_at"),
                        "not_modified": True}
    body_f.write_bytes(body)
    meta = {"etag": h.get("etag"), "last_modified": h.get("last-modified"), "fetched_at": now, "checked_at": now}
    meta_f.write_text(json.dumps(meta))
    return body, {"ok": True, "stale": False, "error": None, "fetched_at": now, "not_modified": False}


# ---------------------------------------------------------------------------
# Parsers (pure; tested with fixtures)
# ---------------------------------------------------------------------------

def _int(v: str) -> int:
    return int(str(v).strip())


def _utc_iso(s: str) -> str:
    """'2025-08-31 09:59:02 -0700' -> '2025-08-31T16:59:02+00:00'."""
    return datetime.strptime(s.strip(), "%Y-%m-%d %H:%M:%S %z").astimezone(timezone.utc).isoformat()


def parse_erdos_history(text: str) -> list[dict]:
    """Rows of statistics_history.csv in file order.

    Header: commit,date,total_problems,lean_formalized,oeis_linked,total_solved,proved,disproved,
    solved,lean_solved,open. Rows before 2025-12-12 have 10 fields (no 'open'); 'open' is then None,
    never derived. Malformed rows are skipped. 'line' is the 1-based line number in the file."""
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header or header[:10] != ERDOS_COLS[:10]:
        raise ValueError(f"unexpected Erdős header: {header}")
    rows = []
    for n, r in enumerate(reader, start=2):
        if len(r) not in (10, 11):
            continue
        try:
            row = {"line": n, "commit": r[0].strip(), "t": _utc_iso(r[1])}
            for i, k in enumerate(ERDOS_COLS[2:10], start=2):
                row[k] = _int(r[i])
            row["open"] = _int(r[10]) if len(r) == 11 and r[10].strip() else None
        except (ValueError, IndexError):
            continue
        rows.append(row)
    return rows


def erdos_series(rows: list[dict], key: str = "total_solved") -> list[dict]:
    """Compact Erdős points for one column: the last row of each UTC day on which `key` changed,
    plus the first and the last row. Every point is one real CSV row (nothing synthesized)."""
    if not rows:
        return []
    by_day: dict[str, dict] = {}
    for r in rows:
        by_day[r["t"][:10]] = r                       # last row of the day wins
    days = sorted(by_day)
    keep, prev = [rows[0]], rows[0][key]
    for d in days:
        r = by_day[d]
        if r is rows[0]:
            continue
        if r[key] != prev:
            keep.append(r)
            prev = r[key]
    if keep[-1] is not rows[-1]:
        keep.append(rows[-1])
    return keep


def _flag(v: str) -> bool:
    return str(v).strip().lower() in ("true", "1", "yes")


def parse_epoch_open(zip_bytes: bytes) -> dict:
    """open_problems_metadata.csv -> {n_problems, solves:[{date, problem_id, title, solver, row}]}.

    Solver type: solved_by_human -> 'human'; solved_by_ai_and_human -> 'human+AI'; otherwise a solved
    problem is 'AI' (Epoch's split; there is no separate solved_by_ai column)."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        name = next((n for n in z.namelist() if n.rsplit("/", 1)[-1] == EPOCH_OPEN_FILE), None)
        if not name:
            raise ValueError(f"{EPOCH_OPEN_FILE} not in zip")
        text = z.read(name).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    missing = EPOCH_OPEN_COLS - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"Epoch open problems: missing columns {sorted(missing)}")
    n, solves, undated = 0, [], 0
    for line, r in enumerate(reader, start=2):
        n += 1
        if not _flag(r["solved"]):
            continue
        d = (r["solved_date"] or "").strip()[:10]
        try:
            datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            undated += 1
            continue
        solver = "human" if _flag(r["solved_by_human"]) else (
            "human+AI" if _flag(r["solved_by_ai_and_human"]) else "AI")
        solves.append({"date": d, "problem_id": r["problem_id"].strip(), "title": r["title"].strip(),
                       "solver": solver, "row": line})
    solves.sort(key=lambda s: (s["date"], s["problem_id"]))
    return {"n_problems": n, "solves": solves, "undated_solves": undated}


def parse_frontiermath(zip_bytes: bytes) -> dict:
    """frontiermath*.csv -> {series_id: [rows]} with model, org, score, release, run, id, row, file."""
    out = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        names = {n.rsplit("/", 1)[-1]: n for n in z.namelist()}
        for fname, (sid, *_rest) in FM_FILES.items():
            if fname not in names:
                continue
            reader = csv.DictReader(io.StringIO(z.read(names[fname]).decode("utf-8-sig")))
            missing = FM_COLS - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"{fname}: missing columns {sorted(missing)}")
            rows = []
            for line, r in enumerate(reader, start=2):
                try:
                    score = float(r["Best score (across scorers)"] or r.get("mean_score") or "")
                    rel = r["Release date"].strip()[:10]
                    datetime.strptime(rel, "%Y-%m-%d")
                except ValueError:
                    continue
                rows.append({"model": r["Model version"].strip(), "org": (r["Organization"] or "").strip(),
                             "score": score, "release": rel, "run": (r["Started at"] or "").strip()[:10],
                             "id": (r["id"] or "").strip(), "row": line, "file": fname})
            out[sid] = rows
    if not out:
        raise ValueError("no FrontierMath files in benchmark zip")
    return out


def frontier_records(rows: list[dict]) -> list[dict]:
    """Running best by release date: keep only rows that set a new best score (real rows only)."""
    best, keep = -1.0, []
    for r in sorted(rows, key=lambda r: (r["release"], -r["score"], r["model"])):
        if r["score"] > best:
            keep.append(r)
            best = r["score"]
    return keep


# ---------------------------------------------------------------------------
# Series assembly: every point carries its tooltip fields + source link
# ---------------------------------------------------------------------------

def build_erdos(rows: list[dict]) -> list[dict]:
    def pt(r, v, label, split, note):
        return {"d": r["t"][:10], "v": v, "label": label, "split": split, "note": note,
                "ref": f"statistics_history.csv line {r['line']} · commit {r['commit'][:7]}",
                "url": ERDOS_COMMIT + r["commit"]}

    solved = [pt(r, r["total_solved"], f"{r['total_solved']} solved",
                 {"proved": r["proved"], "disproved": r["disproved"], "otherwise solved": r["solved"]},
                 f"{r['total_problems']} problems in database · no AI attribution")
              for r in erdos_series(rows, "total_solved")]
    lean = [pt(r, r["lean_solved"], f"{r['lean_solved']} with a Lean-formalized solution", None,
               "need not be a subset of the solved count") for r in erdos_series(rows, "lean_solved")]
    total = [pt(r, r["total_problems"], f"{r['total_problems']} problems in database", None,
                "database coverage, not solves") for r in erdos_series(rows, "total_problems")]
    start = rows[0]["t"][:10] if rows else None
    base = {"panel": "erdos", "source": "erdos", "src": ERDOS_CSV_URL, "start": start,
            "start_note": "Erdős tracking begins (database start)"}
    return [
        {**base, "id": "erdos_solved", "label": "Erdős problems solved", "color": "#00e676", "points": solved},
        {**base, "id": "erdos_lean", "label": "Lean-formalized solutions", "color": "#2979ff", "points": lean},
        {**base, "id": "erdos_total", "label": "Problems in database", "color": "#5d7285", "dashed": True,
         "points": total},
    ]


def build_epoch_open(parsed: dict) -> list[dict]:
    solves = parsed["solves"]
    cum = {"AI": 0, "human+AI": 0, "human": 0}
    events = []
    for s in solves:
        cum[s["solver"]] += 1
        events.append((s, dict(cum)))
    # Collapse same-day solves into one point per day (the day's last cumulative state).
    by_day: dict[str, list] = {}
    for s, c in events:
        by_day.setdefault(s["date"], []).append((s, c))
    series = {"AI": [], "human+AI": [], "human": []}
    for d in sorted(by_day):
        day = by_day[d]
        c = day[-1][1]
        probs = [s for s, _ in day]
        names = "; ".join(f"{p['title']} ({p['solver']})" for p in probs)
        rows = ", ".join(str(p["row"]) for p in probs)
        for k in series:
            series[k].append({
                "d": d, "v": c[k], "label": f"{c[k]} solved by {k}",
                "split": {"AI": c["AI"], "human+AI": c["human+AI"], "human": c["human"]},
                "note": f"solved this day: {names} · {sum(c.values())} of {parsed['n_problems']} solved",
                "ref": f"{EPOCH_OPEN_FILE} row {rows}",
                "url": f"{EPOCH_OPEN_PAGE}/{probs[-1]['problem_id']}", "problems": [p["problem_id"] for p in probs],
            })
    start = solves[0]["date"] if solves else None
    base = {"panel": "epoch", "source": "epoch_open", "src": EPOCH_OPEN_URL, "start": start,
            "start_note": "first recorded solve (list published Mar 2026)"}
    colors = {"AI": "#ff6d00", "human+AI": "#ffd600", "human": "#c8d6e2"}
    return [{**base, "id": f"epoch_{k.replace('+', '_').lower()}", "label": f"{k} solves (cumulative)",
             "color": colors[k], "points": pts} for k, pts in series.items()]


def build_frontiermath(parsed: dict) -> list[dict]:
    out = []
    for fname, (sid, label, color, dashed) in FM_FILES.items():
        rows = parsed.get(sid) or []
        recs = frontier_records(rows)
        page = "https://epoch.ai/benchmarks/frontiermath-tier-4" if "tier_4" in fname else EPOCH_BENCH_PAGE
        pts = [{"d": r["release"], "v": round(r["score"] * 100, 1),
                "label": f"{r['score'] * 100:.1f}% best score",
                "split": None,
                "note": f"{r['model']} ({r['org']}) · released {r['release']} · evaluated {r['run'] or 'n/a'}",
                "ref": f"benchmark_data.zip/{fname} row {r['row']} · id {r['id']}",
                "url": page, "row": r["row"], "file": fname, "id": r["id"]}
               for r in recs]
        if not pts:
            continue
        out.append({"panel": "frontiermath", "source": "frontiermath", "src": EPOCH_BENCH_URL, "id": sid, "label": label,
                    "color": color, "dashed": dashed, "points": pts, "start": pts[0]["d"],
                    "start_note": f"earliest-released model scored (evaluated {recs[0]['run'] or 'n/a'})"})
    return out


PANELS = [
    {"id": "erdos", "title": "Erdős problems (database totals)", "unit": "problems"},
    {"id": "epoch", "title": "Epoch open problems solved, by solver", "unit": "problems"},
    {"id": "frontiermath", "title": "FrontierMath best score (by model release date)", "unit": "%"},
]


def build(previous: dict | None = None, cache_dir: Path | None = None) -> dict:
    """Fetch all three feeds and assemble the math payload. Never raises for feed failures."""
    previous = previous or {}
    prev_series = {s["id"]: s for s in previous.get("series") or []}
    jobs = [
        ("erdos", ERDOS_CSV_URL, lambda b: build_erdos(parse_erdos_history(b.decode("utf-8-sig")))),
        ("epoch_open", EPOCH_OPEN_URL, lambda b: build_epoch_open(parse_epoch_open(b))),
        ("frontiermath", EPOCH_BENCH_URL, lambda b: build_frontiermath(parse_frontiermath(b))),
    ]
    series, sources = [], {}
    for key, url, parse in jobs:
        body, info = fetch_cached(key, url, cache_dir)
        status = "ok" if info["ok"] else ("stale" if info["stale"] else UNAVAILABLE)
        got = []
        if body is not None:
            try:
                got = parse(body)
            except Exception as e:  # format change: keep the previous good series
                _log(f"{key} parse failed: {e!r}")
                status = UNAVAILABLE
        if not got:
            got = [s for s in prev_series.values() if s.get("source") == key]
            if got:
                status = "stale"
        series.extend(got)
        starts = [s["start"] for s in got if s.get("start")]
        ends = [p["d"] for s in got for p in s["points"]]
        sources[key] = {**SOURCES[key], "status": status, "fetched_at": info.get("fetched_at"),
                        "start": min(starts) if starts else None, "end": max(ends) if ends else None}
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "title": "Math problems solved",
        "panels": PANELS,
        "sources": sources,
        "series": series,
        "caveats": CAVEATS,
        "method": "One point per real source row; step lines; shared calendar-year x-axis; "
                  "linear y per panel (small multiples, no log scale).",
    }


def load() -> dict:
    """The last built payload, or an 'unavailable' shell (for /api/math and the static build)."""
    try:
        return json.loads(config.MATH_FILE.read_text())
    except (OSError, ValueError):
        return {"title": "Math problems solved", "panels": PANELS, "series": [], "caveats": CAVEATS,
                "sources": {k: {**v, "status": UNAVAILABLE} for k, v in SOURCES.items()}}


def refresh() -> dict:
    prev = load()
    data = build(prev)
    config.MATH_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = config.MATH_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    tmp.replace(config.MATH_FILE)
    return data


def due() -> bool:
    try:
        age = datetime.now(timezone.utc).timestamp() - config.MATH_FILE.stat().st_mtime
    except OSError:
        return True
    return age > config.MATH_REFRESH_H * 3600 * 0.9


if __name__ == "__main__":
    d = refresh()
    for k, s in d["sources"].items():
        print(f"{k}: {s['status']} · {s['start']} → {s['end']}")
    print(f"{len(d['series'])} series, {sum(len(s['points']) for s in d['series'])} points -> {config.MATH_FILE}")
