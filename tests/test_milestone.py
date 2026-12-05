"""Singularity milestone latch (ADR 0016). Offline: synthetic si_history only."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from singularity_atlas import config, milestone, scoring, store

T0 = datetime(2026, 11, 1, tzinfo=timezone.utc)


def snap(ts: datetime, si: float, vec: float = 60.0, n_vec_hot: int = 8, stories: int = 90) -> dict:
    names = config.VECTOR_NAMES
    return {"ts": ts.isoformat(), "si": si, "n_stories_24h": stories,
            "vectors": {v: {"score": vec if i < n_vec_hot else 5.0} for i, v in enumerate(names)}}


def day(d: int, si: float, n: int = 96, **kw) -> list[dict]:
    start = T0 + timedelta(days=d)
    return [snap(start + timedelta(minutes=15 * i), si, **kw) for i in range(n)]


def hist(*days: list[dict]) -> list[dict]:
    return [s for d in days for s in d]


def now_after(d: int) -> datetime:
    return T0 + timedelta(days=d + 1, hours=1)


def run(history, feed_obs=None, now=None, events=None):
    now = now or now_after(max(_utc_day(history)))
    days = milestone.summarize_days(history, feed_obs, now)
    return milestone.evaluate(events or [], days, now)


def _utc_day(history):
    return {(datetime.fromisoformat(s["ts"]) - T0).days for s in history}


class TestDaySummary:
    def test_median_not_spike(self):
        d = day(0, 20.0)
        d[10]["si"] = 100.0                      # one spiky snapshot
        s = milestone.summarize_days(d, now=now_after(0))[0]
        assert s["si_median"] == 20.0 and s["si_max"] == 100.0

    def test_today_excluded(self):
        h = hist(day(0, 50), day(1, 50))
        assert [x["day"] for x in milestone.summarize_days(h, now=T0 + timedelta(days=1, hours=3))] == ["2026-11-01"]

    def test_evidence_hash_stable(self):
        a = milestone.summarize_days(day(0, 40), now=now_after(0))[0]["evidence_hash"]
        b = milestone.summarize_days(list(reversed(day(0, 40))), now=now_after(0))[0]["evidence_hash"]
        assert a == b and len(a) == 64


class TestLatching:
    def test_latches_after_three_days(self):
        new = run(hist(day(0, 50), day(1, 50), day(2, 50)))
        assert [(e["gate"], e["first_confirmed"], e["streak_start"]) for e in new] == [(34, "2026-11-03", "2026-11-01")]
        e = new[0]
        assert e["formula_version"] == milestone.formula_version()
        assert len(e["evidence"]["days"]) == 3 and len(e["evidence"]["hash"]) == 64

    def test_two_days_not_enough(self):
        assert run(hist(day(0, 80), day(1, 80))) == []

    def test_gap_breaks_streak(self):
        assert run(hist(day(0, 80), day(1, 80), day(3, 80))) == []

    def test_dip_breaks_streak(self):
        assert run(hist(day(0, 80), day(1, 20), day(2, 80), day(3, 80))) == []

    def test_all_gates_at_100(self):
        new = run(hist(day(0, 100), day(1, 100), day(2, 100)))
        assert sorted(e["gate"] for e in new) == [34, 67, 100]
        st = milestone.fold(new)
        assert st["gate"] == 100 and st["status"] == "confirmed"

    def test_no_latch_on_thin_days_few_stories(self):
        assert run(hist(*(day(i, 70, stories=12) for i in range(4)))) == []

    def test_no_latch_when_few_vectors_above_floor(self):
        assert run(hist(*(day(i, 70, n_vec_hot=3) for i in range(4)))) == []

    def test_no_latch_on_low_coverage(self):
        assert run(hist(*(day(i, 70, n=20) for i in range(4)))) == []

    def test_no_latch_on_unhealthy_feeds(self):
        h = hist(*(day(i, 70) for i in range(3)))
        obs = {f"2026-11-0{i + 1}": [0.4] * 10 for i in range(3)}
        assert run(h, feed_obs=obs) == []
        ok = {f"2026-11-0{i + 1}": [0.9] * 10 for i in range(3)}
        assert {e["gate"] for e in run(h, feed_obs=ok)} == {34, 67}


class TestMonotonic:
    def test_quiet_days_never_unlatch(self):
        ev = run(hist(day(0, 70), day(1, 70), day(2, 70)))
        assert milestone.fold(ev)["gate"] == 67
        quiet = hist(day(0, 70), day(1, 70), day(2, 70), *(day(i, 5, stories=3) for i in range(3, 20)))
        more = run(quiet, events=ev)
        assert more == []
        assert milestone.fold(ev + more)["gate"] == 67

    def test_highest_gate_only_rises(self):
        ev = run(hist(day(0, 50), day(1, 50), day(2, 50)))
        assert milestone.fold(ev)["gate"] == 34
        h2 = hist(day(0, 50), day(1, 50), day(2, 50), day(5, 70), day(6, 70), day(7, 70))
        ev2 = ev + run(h2, events=ev)
        st = milestone.fold(ev2)
        assert st["gate"] == 67 and st["first_confirmed"] == "2026-11-08"
        assert next(g for g in st["gates"] if g["gate"] == 34)["first_confirmed"] == "2026-11-03"


class TestUnlatch:
    def setup_method(self):
        self.ev = run(hist(day(0, 70), day(1, 70), day(2, 70)))

    def test_requires_reason_code(self):
        with pytest.raises(ValueError):
            milestone.make_unlatch(self.ev, 67, "quiet_day", "x", "Nic")

    def test_requires_evidence_and_actor(self):
        with pytest.raises(ValueError):
            milestone.make_unlatch(self.ev, 67, "falsified", " ", "Nic")
        with pytest.raises(ValueError):
            milestone.make_unlatch(self.ev, 67, "falsified", "feed duplicated stories", "")

    def test_cannot_unlatch_unlatched_gate(self):
        with pytest.raises(ValueError):
            milestone.make_unlatch(self.ev, 100, "falsified", "x", "Nic")

    def test_explicit_unlatch_logged_and_effective(self):
        u = milestone.make_unlatch(self.ev, 67, "metric_superseded", "SI formula v2", "Nic",
                                   now=now_after(5))
        assert {"reason", "evidence", "actor", "ts"} <= set(u)
        st = milestone.fold(self.ev + [u])
        assert st["gate"] == 34
        assert next(g for g in st["gates"] if g["gate"] == 67)["reason"] == "metric_superseded"

    def test_relatch_only_from_days_after_unlatch(self):
        u = milestone.make_unlatch(self.ev, 67, "falsified", "dup feed", "Nic", now=now_after(2))
        h = hist(day(0, 70), day(1, 70), day(2, 70))
        assert run(h, events=self.ev + [u], now=now_after(4)) == []      # same days can't re-latch it
        h2 = h + hist(day(4, 70), day(5, 70), day(6, 70))
        again = run(h2, events=self.ev + [u])
        assert [(e["gate"], e["first_confirmed"]) for e in again] == [(67, "2026-11-07")]


class TestReview:
    def test_missing_feeds_open_review_not_unlatch(self):
        h = hist(day(0, 70), day(1, 70), day(2, 70))
        ev = run(h)
        now = T0 + timedelta(days=2, hours=23)
        rv = milestone.review_transition(milestone.fold(ev), h, 0.4, now)
        assert rv["event"] == "review_open"
        st = milestone.fold(ev + [rv])
        assert st["status"] == "under_review" and st["gate"] == 67
        close = milestone.review_transition(st, h, 0.9, now)
        assert close["event"] == "review_close"
        assert milestone.fold(ev + [rv, close])["status"] == "confirmed"

    def test_stale_history_opens_review(self):
        h = hist(day(0, 70), day(1, 70), day(2, 70))
        ev = run(h)
        rv = milestone.review_transition(milestone.fold(ev), h, 0.9, now_after(2) + timedelta(hours=8))
        assert rv and rv["event"] == "review_open"

    def test_no_review_without_latch(self):
        assert milestone.review_transition(milestone.fold([]), [], 0.0, T0) is None


class TestLiveLedger:
    def _write_history(self, h):
        for s in h:
            store.append_si(s)

    def _health(self, now, ok=True):
        return {f["id"]: {"ok": ok, "last_fetch": now.isoformat()} for f in config.FEEDS}

    def test_update_live_latches_and_is_idempotent(self):
        self._write_history(hist(day(0, 70), day(1, 70), day(2, 70), day(3, 70, n=4)))
        now = T0 + timedelta(days=3, minutes=50)
        a = milestone.update_live(self._health(now), now=now)
        assert a["gate"] == 67 and a["first_confirmed"] == "2026-11-03"
        lines1 = config.SI_MILESTONES_FILE.read_text().splitlines()
        for _ in range(3):                                      # replays add nothing
            milestone.update_live(self._health(now), now=now)
        lines2 = config.SI_MILESTONES_FILE.read_text().splitlines()
        assert lines2 == lines1 and len(lines1) == 2
        assert milestone.current()["gate"] == 67

    def test_ledger_is_append_only(self):
        self._write_history(hist(day(0, 70), day(1, 70), day(2, 70), day(3, 70, n=4)))
        now = T0 + timedelta(days=3, minutes=50)
        milestone.update_live(self._health(now), now=now)
        before = config.SI_MILESTONES_FILE.read_text()
        milestone.update_live(self._health(now, ok=False), now=now)          # review opens
        milestone.unlatch(67, "operator_judgment", "test", "Nic", now=now)
        after = config.SI_MILESTONES_FILE.read_text()
        assert after.startswith(before)
        kinds = [json.loads(x)["event"] for x in after.splitlines()]
        assert kinds == ["latch", "latch", "review_open", "unlatch"]
        assert milestone.current()["gate"] == 34

    def test_si_history_untouched(self):
        self._write_history(hist(day(0, 70), day(1, 70), day(2, 70)))
        before = config.SI_HISTORY_FILE.read_bytes()
        now = now_after(2)
        milestone.update_live(self._health(now), now=now)
        assert config.SI_HISTORY_FILE.read_bytes() == before

    def test_cli_unlatch_and_status(self, capsys):
        self._write_history(hist(day(0, 50), day(1, 50), day(2, 50)))
        now = now_after(2)
        milestone.update_live(self._health(now), now=now)
        assert milestone.main(["unlatch", "--gate", "34", "--reason", "source_gone",
                               "--evidence", "feed retired", "--actor", "Nic"]) == 0
        milestone.main(["status"])
        out = capsys.readouterr().out
        assert '"reason": "source_gone"' in out and '"gate": null' in out


class TestUnchangedSI:
    def test_compute_si_has_no_milestone_fields(self, monkeypatch):
        monkeypatch.setattr(scoring.store, "recent_stories", lambda **k: [])
        monkeypatch.setattr(scoring.store, "convergence", lambda **k: [])
        snap = scoring.compute_si()
        assert "milestone" not in snap and set(snap) == {
            "ts", "si", "epoch", "countdown", "vectors", "convergent_entities", "n_stories_24h", "delta"}

    def test_public_view_shape(self):
        v = milestone.public_view(milestone.fold([]))
        assert v["status"] == "none" and v["gate"] is None
        assert v["rule"]["confirm_days"] == 3 and v["rule"]["day_value"] == "median"


class TestPublicOutput:
    def _load(self, name):
        import importlib.util
        from pathlib import Path
        p = Path(__file__).resolve().parent.parent / "scripts" / f"{name}.py"
        spec = importlib.util.spec_from_file_location(name, p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def _latched_view(self):
        ev = run(hist(day(0, 70), day(1, 70), day(2, 70)))
        u = milestone.make_unlatch(ev, 67, "falsified", "secret evidence text", "Nic", now=now_after(3))
        return milestone.public_view(milestone.fold(ev + [u]))

    def test_build_live_site_whitelists(self):
        m = self._latched_view()
        m["ledger"] = [{"actor": "Nic"}]
        out = self._load("build_live_site").public_milestone(m)
        assert "ledger" not in out and out["gate"] == 34 and out["status"] == "confirmed"
        assert "secret evidence text" not in json.dumps(out) and "Nic" not in json.dumps(out)

    def test_build_live_site_rejects_garbage(self):
        bl = self._load("build_live_site")
        assert bl.public_milestone(None) == {"gate": None, "status": "none"}
        assert bl.public_milestone({"status": "hacked"}) == {"gate": None, "status": "none"}

    def test_export_slim_milestone(self):
        ex = self._load("export_public_snapshot")
        out = ex.public_milestone(self._latched_view())
        assert set(out) == {"gate", "name", "first_confirmed", "status"} and out["gate"] == 34


class TestPublishFallback:
    def test_sync_cli_then_build_fallback(self, tmp_path, monkeypatch, capsys):
        for s in hist(day(0, 50), day(1, 50), day(2, 50)):
            store.append_si(s)
        assert milestone.main(["sync"]) == 0
        view = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
        assert view["gate"] == 34 and view["first_confirmed"] == "2026-11-03"
        f = tmp_path / "m.json"
        f.write_text(json.dumps(view))
        monkeypatch.setenv("ATLAS_MILESTONE_FILE", str(f))
        bl = TestPublicOutput()._load("build_live_site")
        st = bl.sanitize_state({"feeds": {}, "llm": {}})          # old backend: no milestone field
        assert st["milestone"]["gate"] == 34 and st["milestone"]["status"] == view["status"]  # stale -> under_review
        ex = TestPublicOutput()._load("export_public_snapshot")
        assert ex.slim({"si": {}})["milestone"]["gate"] == 34

    def test_backend_value_wins_over_fallback(self, tmp_path, monkeypatch):
        f = tmp_path / "m.json"
        f.write_text(json.dumps({"gate": 34, "status": "confirmed"}))
        monkeypatch.setenv("ATLAS_MILESTONE_FILE", str(f))
        bl = TestPublicOutput()._load("build_live_site")
        st = bl.sanitize_state({"milestone": {"gate": 67, "status": "confirmed"}})
        assert st["milestone"]["gate"] == 67
