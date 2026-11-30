"""Math problems solved (ADR 0015): parsers, grounding of every tooltip, and failure handling.

Offline: fixture CSVs under tests/fixtures/math are zipped in-memory, and the HTTP layer is stubbed.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import urllib.error
import zipfile
from pathlib import Path

import pytest

from singularity_atlas import config, math_chart, math_feeds as mf

FIX = Path(__file__).parent / "fixtures" / "math"
ROOT = Path(__file__).resolve().parent.parent


def _zip(*names: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, (FIX / n).read_text())
    return buf.getvalue()


ERDOS = (FIX / "statistics_history.csv").read_text()
OPEN_ZIP = _zip("open_problems_metadata.csv", "open_problems_prompts.csv")
BENCH_ZIP = _zip("frontiermath_tiers_1_3_v2.csv", "frontiermath_erdos.csv")
BODIES = {mf.ERDOS_CSV_URL: ERDOS.encode(), mf.EPOCH_OPEN_URL: OPEN_ZIP, mf.EPOCH_BENCH_URL: BENCH_ZIP}


@pytest.fixture()
def http_ok(monkeypatch):
    calls = []

    def fake(url, headers):
        calls.append((url, dict(headers)))
        if headers.get("If-None-Match") == "etag-1":
            return 304, b"", {}
        return 200, BODIES[url], {"etag": "etag-1", "last-modified": "Sun, 29 Nov 2026 12:00:00 GMT"}

    monkeypatch.setattr(mf, "_http_get", fake)
    return calls


@pytest.fixture()
def http_down(monkeypatch):
    def fake(url, headers):
        raise urllib.error.URLError("network down")
    monkeypatch.setattr(mf, "_http_get", fake)


# --------------------------------------------------------------------------- parsers

class TestErdosParser:
    def test_ten_and_eleven_field_rows(self):
        rows = mf.parse_erdos_history(ERDOS)
        assert len(rows) == 6                              # the malformed line is skipped
        assert rows[0]["open"] is None                     # 10-field rows: 'open' absent, never derived
        assert rows[-2]["open"] == 690 and rows[-1]["open"] == 630
        assert rows[0]["t"] == "2025-08-31T16:59:02+00:00"  # offsets normalised to UTC
        assert rows[-1]["total_solved"] == 591 and rows[-1]["lean_solved"] == 435

    def test_line_numbers_point_at_the_file(self):
        lines = ERDOS.splitlines()
        for r in mf.parse_erdos_history(ERDOS):
            assert lines[r["line"] - 1].startswith(r["commit"])

    def test_bad_header_raises(self):
        with pytest.raises(ValueError):
            mf.parse_erdos_history("a,b,c\n1,2,3\n")

    def test_compaction_keeps_only_real_change_rows(self):
        rows = mf.parse_erdos_history(ERDOS)
        pts = mf.erdos_series(rows, "total_solved")
        assert pts[0] is rows[0] and pts[-1] is rows[-1]
        assert all(any(p is r for r in rows) for p in pts)        # every point IS a source row
        assert [p["total_solved"] for p in pts] == [1, 2, 355, 415, 591]
        # 2025-09-02 repeats 355 -> dropped; 08-31 keeps the day's first and last rows only because
        # the value changed within the day.


class TestEpochOpenParser:
    def test_solver_split_and_dates(self):
        d = mf.parse_epoch_open(OPEN_ZIP)
        assert d["n_problems"] == 6 and d["undated_solves"] == 1
        by = {s["problem_id"]: s["solver"] for s in d["solves"]}
        assert by == {"p-ai-1": "AI", "p-hai": "human+AI", "p-ai-2": "AI", "p-hum": "human"}
        assert [s["date"] for s in d["solves"]] == sorted(s["date"] for s in d["solves"])

    def test_prompts_are_never_read(self):
        data = mf.build_epoch_open(mf.parse_epoch_open(OPEN_ZIP))
        assert "SECRET PROMPT" not in json.dumps(data)

    def test_missing_column_raises(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("open_problems_metadata.csv", "problem_id,title\nx,y\n")
        with pytest.raises(ValueError):
            mf.parse_epoch_open(buf.getvalue())

    def test_cumulative_lines_are_exact(self):
        series = {s["id"]: s for s in mf.build_epoch_open(mf.parse_epoch_open(OPEN_ZIP))}
        ai = [(p["d"], p["v"]) for p in series["epoch_ai"]["points"]]
        assert ai == [("2026-06-09", 1), ("2026-07-27", 2), ("2026-08-01", 2)]
        last = series["epoch_human"]["points"][-1]
        assert last["split"] == {"AI": 2, "human+AI": 1, "human": 1}


class TestFrontierMathParser:
    def test_records_only_and_no_log_urls(self):
        parsed = mf.parse_frontiermath(BENCH_ZIP)
        assert "no-date" not in [r["model"] for r in parsed["fm_t13_v2"]]   # undated rows skipped
        recs = mf.frontier_records(parsed["fm_t13_v2"])
        assert [r["model"] for r in recs] == ["old-model", "better", "best"]
        out = json.dumps(mf.build_frontiermath(parsed))
        assert "staging-private" not in out and "inspect_ai_logs" not in out

    def test_missing_files_are_skipped_but_empty_zip_raises(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("README.md", "x")
        with pytest.raises(ValueError):
            mf.parse_frontiermath(buf.getvalue())


# --------------------------------------------------------------------------- grounding

def _source_rows():
    erdos = {i: line.split(",") for i, line in enumerate(ERDOS.splitlines(), start=1)}
    def rows(name):
        return {i: r for i, r in enumerate(csv.DictReader(io.StringIO((FIX / name).read_text())), start=2)}
    return erdos, rows("open_problems_metadata.csv"), {
        "frontiermath_tiers_1_3_v2.csv": rows("frontiermath_tiers_1_3_v2.csv"),
        "frontiermath_erdos.csv": rows("frontiermath_erdos.csv")}


def test_every_tooltip_entry_maps_to_a_real_source_row(http_ok):
    data = mf.build()
    erdos, epoch, fm = _source_rows()
    n = 0
    for s in data["series"]:
        assert s["src"] in (mf.ERDOS_CSV_URL, mf.EPOCH_OPEN_URL, mf.EPOCH_BENCH_URL)
        assert data["sources"][s["source"]]["url"] == s["src"]
        for p in s["points"]:
            n += 1
            for k in ("d", "v", "label", "ref", "url"):
                assert p.get(k) not in (None, ""), (s["id"], k)
            assert p["url"].startswith("https://")
            if s["source"] == "erdos":
                line = int(p["ref"].split("line ")[1].split(" ")[0])
                row = erdos[line]
                assert p["url"].endswith(row[0])                         # commit link = that row's commit
                assert mf._utc_iso(row[1])[:10] == p["d"]                  # same UTC day as the row
                col = {"erdos_solved": 5, "erdos_lean": 9, "erdos_total": 2}[s["id"]]
                assert int(row[col]) == p["v"]
            elif s["source"] == "epoch_open":
                for pid in p["problems"]:
                    match = [r for r in epoch.values() if r["problem_id"] == pid]
                    assert match and match[0]["solved_date"] == p["d"] and match[0]["solved"] == "True"
                assert p["url"] == f"{mf.EPOCH_OPEN_PAGE}/{p['problems'][-1]}"
                assert sum(p["split"].values()) == sum(
                    1 for r in epoch.values() if r["solved"] == "True" and r["solved_date"] and r["solved_date"] <= p["d"])
            else:
                row = fm[p["file"]][p["row"]]
                assert row["id"] == p["id"] and row["Release date"] == p["d"]
                assert round(float(row["Best score (across scorers)"]) * 100, 1) == p["v"]
    assert n > 10


def test_no_synthetic_points_before_a_series_starts(http_ok):
    data = mf.build()
    for s in data["series"]:
        assert s["start"] == min(p["d"] for p in s["points"])
        assert [p["d"] for p in s["points"]] == sorted(p["d"] for p in s["points"])
    assert data["sources"]["erdos"]["start"] == "2025-08-31"
    assert data["sources"]["epoch_open"]["start"] == "2026-06-09"
    assert data["sources"]["frontiermath"]["start"] == "2024-01-25"


# --------------------------------------------------------------------------- fetch / failure

def test_conditional_get_uses_cache(http_ok):
    mf.build()
    mf.build()
    second = [h for _u, h in http_ok[3:]]
    assert all(h.get("If-None-Match") == "etag-1" for h in second)
    assert all(h.get("If-Modified-Since") for h in second)


def test_network_down_without_cache_degrades(http_down):
    data = mf.build()
    assert data["series"] == []
    assert {s["status"] for s in data["sources"].values()} == {mf.UNAVAILABLE}


def test_network_down_with_cache_is_stale_not_empty(http_ok, monkeypatch):
    first = mf.build()
    monkeypatch.setattr(mf, "_http_get", lambda u, h: (_ for _ in ()).throw(TimeoutError("slow")))
    data = mf.build()
    assert {s["status"] for s in data["sources"].values()} == {"stale"}
    assert len(data["series"]) == len(first["series"])


def test_parse_failure_keeps_previous_series(http_ok, monkeypatch):
    prev = mf.build()
    monkeypatch.setitem(BODIES, mf.EPOCH_OPEN_URL, b"not a zip")
    for f in Path(config.MATH_CACHE_DIR).glob("*"):
        f.unlink()
    data = mf.build(previous=prev)
    assert data["sources"]["epoch_open"]["status"] == "stale"
    assert [s["id"] for s in data["series"] if s["source"] == "epoch_open"]


def test_refresh_writes_file_and_load_reads_it(http_ok):
    mf.refresh()
    assert config.MATH_FILE.exists()
    assert mf.load()["series"]
    assert not mf.due()


def test_load_without_file_is_unavailable_shell():
    d = mf.load()
    assert d["series"] == [] and all(s["status"] == mf.UNAVAILABLE for s in d["sources"].values())


# --------------------------------------------------------------------------- outputs

def _build_live_site():
    spec = importlib.util.spec_from_file_location("build_live_site", ROOT / "scripts" / "build_live_site.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_static_build_whitelists_and_sanitizes(http_ok):
    data = mf.build()
    data["sources"]["erdos"]["status"] = "HTTPError 429 Too Many Requests"
    data["series"][0]["points"][0]["url"] = "javascript:alert(1)"
    data["series"][0]["points"][0]["secret"] = "x"
    out = _build_live_site().load_math(lambda path: data)
    assert out["sources"]["erdos"]["status"] == "temporarily unavailable"
    assert out["series"][0]["points"][0]["url"] is None
    assert "secret" not in out["series"][0]["points"][0]
    assert all(s["src"].startswith("https://") for s in out["series"])


def test_static_build_falls_back_when_api_missing(monkeypatch, tmp_path):
    mod = _build_live_site()
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    def boom(path):
        raise OSError("404")
    out = mod.load_math(boom)
    assert out["series"] == []


def test_board_svg_has_one_linked_titled_dot_per_point(http_ok):
    data = mf.build()
    svg = math_chart.render_svg(data)
    n = sum(len(s["points"]) for s in data["series"])
    assert svg.count("<circle") == n and svg.count("<title>") == n
    assert "<script" not in svg and "onclick" not in svg
    assert 'rel="noopener noreferrer"' in svg and "Epoch AI" in svg
    assert "Erdős tracking begins" in svg
    assert "AI Problem &lt;One&gt;" in svg                      # titles are escaped


def test_board_section_carries_attribution_and_caveats(http_ok):
    html = math_chart.render_section(mf.build())
    assert "CC BY 4.0" in html and "Apache-2.0" in html and "no AI attribution" in html


def test_static_shim_and_app_wire_math():
    shim = (ROOT / "web" / "static-shim.js").read_text()
    assert '"/api/math"' in shim and "/data/math.json" in shim
    app = (ROOT / "web" / "app.js").read_text()
    assert 'fetch("/api/math")' in app and "innerHTML" not in app.split("math problems solved (ADR 0015)")[1].split("/* ---------------- polling")[0]
    html = (ROOT / "web" / "index.html").read_text()
    assert 'id="math-chart"' in html and " onclick=" not in html
