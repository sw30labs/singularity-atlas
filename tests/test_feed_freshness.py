"""Offline tests for feeds.feed_status(): ok / stale / broken / never."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from singularity_atlas import config, feeds

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def _health(**overrides) -> dict:
    base = {
        "last_fetch": (NOW - timedelta(hours=1)).isoformat(),
        "ok": True,
        "items": 7,
        "error": None,
        "fetches": 4,
    }
    base.update(overrides)
    return base


def test_every_configured_feed_is_classified_never(monkeypatch):
    monkeypatch.setattr(feeds, "_HEALTH", {})
    status = feeds.feed_status(NOW, 6)
    assert set(status) == {f["id"] for f in config.FEEDS}
    assert all(s["status"] == "never" for s in status.values())
    assert all(s["last_fetch"] is None for s in status.values())


def test_ok_stale_broken_never_across_configured_feeds(monkeypatch):
    health = {
        "arxiv-cs-ai": _health(),  # fresh + ok -> ok
        "openai": _health(last_fetch=(NOW - timedelta(hours=48)).isoformat()),  # old -> stale
        "deepmind": _health(ok=False, items=0,
                            error="deepmind: HTTPError: 500"),  # failed -> broken
        # every other configured feed has no record -> never
    }
    monkeypatch.setattr(feeds, "_HEALTH", health)
    status = feeds.feed_status(NOW, 6)
    assert status["arxiv-cs-ai"]["status"] == "ok"
    assert status["openai"]["status"] == "stale"
    assert status["deepmind"]["status"] == "broken"
    assert status["hn-ai"]["status"] == "never"
    assert {s["status"] for s in status.values()} == {"ok", "stale", "broken", "never"}


def test_broken_wins_over_freshness(monkeypatch):
    monkeypatch.setattr(feeds, "_HEALTH", {"openai": _health(ok=False, error="boom")})
    assert feeds.feed_status(NOW, 6)["openai"]["status"] == "broken"


def test_broken_wins_over_staleness(monkeypatch):
    old = (NOW - timedelta(hours=99)).isoformat()
    monkeypatch.setattr(feeds, "_HEALTH", {"openai": _health(ok=False, last_fetch=old)})
    assert feeds.feed_status(NOW, 6)["openai"]["status"] == "broken"


def test_boundary_exactly_stale_after_h_is_ok(monkeypatch):
    at = (NOW - timedelta(hours=6)).isoformat()
    monkeypatch.setattr(feeds, "_HEALTH", {"openai": _health(last_fetch=at)})
    assert feeds.feed_status(NOW, 6)["openai"]["status"] == "ok"


def test_just_past_stale_after_h_is_stale(monkeypatch):
    past = (NOW - timedelta(hours=6, seconds=1)).isoformat()
    monkeypatch.setattr(feeds, "_HEALTH", {"openai": _health(last_fetch=past)})
    assert feeds.feed_status(NOW, 6)["openai"]["status"] == "stale"


def test_unparseable_last_fetch_is_stale(monkeypatch):
    monkeypatch.setattr(feeds, "_HEALTH", {"openai": _health(last_fetch="not-a-date")})
    assert feeds.feed_status(NOW, 6)["openai"]["status"] == "stale"


def test_missing_last_fetch_is_stale(monkeypatch):
    h = _health()
    h["last_fetch"] = None
    monkeypatch.setattr(feeds, "_HEALTH", {"openai": h})
    assert feeds.feed_status(NOW, 6)["openai"]["status"] == "stale"


def test_defaults_come_from_config(monkeypatch):
    monkeypatch.setattr(feeds, "_HEALTH", {})
    status = feeds.feed_status()
    assert set(status) == {f["id"] for f in config.FEEDS}
    assert config.FEED_STALE_AFTER_H > 0


def test_api_feeds_exposes_status(monkeypatch):
    monkeypatch.setattr(feeds, "_HEALTH", {})
    from singularity_atlas import api
    payload = api.api_feeds()
    assert "status" in payload
    assert set(payload["status"]) == {f["id"] for f in config.FEEDS}
    assert all(s["status"] == "never" for s in payload["status"].values())
