"""Offline tests for singularity_atlas.maintenance. No network, no Neo4j."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from singularity_atlas import maintenance

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def _story(sid: str, title: str, source: str = "test",
           label: str = "Test Feed", url: str | None = None,
           published: str = "2026-12-05T00:00:00+00:00") -> dict:
    return {"id": sid, "source": source, "source_label": label,
            "title": title, "url": url or f"https://example.com/{sid}",
            "summary": "", "published_at": published}


def _status() -> dict:
    return {
        "ok-feed": {"id": "ok-feed", "label": "OK Feed", "kind": "rss",
                    "status": "ok", "last_fetch": "2026-12-05T10:00:00+00:00",
                    "items": 5, "error": None, "fetches": 3, "age_h": 2.0},
        "stale-feed": {"id": "stale-feed", "label": "Stale Feed", "kind": "rss",
                       "status": "stale", "last_fetch": "2026-12-04T00:00:00+00:00",
                       "items": 2, "error": None, "fetches": 9, "age_h": 36.0},
        "broken-feed": {"id": "broken-feed", "label": "Broken Feed", "kind": "rss",
                        "status": "broken", "last_fetch": "2026-12-05T09:00:00+00:00",
                        "items": 0, "error": "HTTP 500", "fetches": 4, "age_h": None},
        "never-feed": {"id": "never-feed", "label": "Never Feed", "kind": "rss",
                       "status": "never", "last_fetch": None,
                       "items": 0, "error": None, "fetches": 0, "age_h": None},
    }


def _dup_stories() -> list[dict]:
    return [
        _story("a", "NVIDIA and OpenAI break ground on 10-gigawatt datacenter in Ohio",
               source="openai", label="OpenAI"),
        _story("b", "Nvidia and OpenAI break ground on 10 gigawatt datacenter in Ohio!",
               source="ars", label="Ars Technica"),
        _story("c", "A completely different story about robots",
               source="verge-ai", label="The Verge AI"),
    ]


def test_normalize_title_strips_case_punctuation_whitespace():
    assert maintenance.normalize_title("  Hello,   WORLD! ") == "hello world"
    assert maintenance.normalize_title("10-gigawatt") == "10 gigawatt"
    assert maintenance.normalize_title(None) == ""
    assert maintenance.normalize_title("!!!") == ""


def test_group_duplicates_groups_same_normalized_title():
    groups = maintenance.group_duplicates(_dup_stories())
    assert len(groups) == 1
    g = groups[0]
    assert g["count"] == 2
    assert [s["id"] for s in g["stories"]] == ["a", "b"]
    assert g["key"] == maintenance.normalize_title(g["title"])


def test_group_duplicates_ignores_unique_and_missing_titles():
    stories = [_story("u1", "Unique story one"), _story("u2", "Unique story two"),
               _story("m1", ""), _story("m2", None)]
    assert maintenance.group_duplicates(stories) == []
    assert maintenance.group_duplicates([]) == []
    assert maintenance.group_duplicates(None) == []


def test_group_duplicates_sorted_by_size_then_key():
    stories = [
        _story("x1", "Beta story"), _story("x2", "Beta story"),
        _story("y1", "Alpha story"), _story("y2", "Alpha story"), _story("y3", "Alpha story"),
    ]
    groups = maintenance.group_duplicates(stories)
    assert [g["key"] for g in groups] == ["alpha story", "beta story"]
    assert groups[0]["count"] == 3


def test_broken_sources_filters_and_sorts():
    status = _status()
    status["aaa-broken"] = {**status["broken-feed"], "id": "aaa-broken"}
    broken = maintenance.broken_sources(status)
    assert [e["id"] for e in broken] == ["aaa-broken", "broken-feed"]
    assert maintenance.broken_sources({}) == []
    assert maintenance.broken_sources(None) == []


def test_render_brief_covers_all_sections():
    brief = maintenance.render_brief(_dup_stories(), now=NOW, status=_status())
    assert brief.startswith("# Maintenance review — 2026-12-05 12:00 UTC")
    for section in ("## Feed freshness", "## Broken sources",
                    "## Duplicate groups", "## Stories"):
        assert section in brief
    # feed freshness summary counts
    assert "ok: 1 · stale: 1 · broken: 1 · never: 1" in brief
    assert "`broken-feed`" in brief and "HTTP 500" in brief
    # broken sources section names the broken feed
    broken_section = brief.split("## Broken sources", 1)[1].split("##", 1)[0]
    assert "broken-feed" in broken_section
    # duplicate group rendered with both source links
    dup_section = brief.split("## Duplicate groups", 1)[1].split("## Stories", 1)[0]
    assert "2 stories" in dup_section
    assert "https://example.com/a" in dup_section
    assert "https://example.com/b" in dup_section
    # per-story source links in the stories section
    stories_section = brief.split("## Stories", 1)[1]
    for sid in ("a", "b", "c"):
        assert f"https://example.com/{sid}" in stories_section
    assert "OpenAI" in stories_section and "Ars Technica" in stories_section


def test_render_brief_without_broken_or_duplicates():
    status = {k: v for k, v in _status().items() if v["status"] != "broken"}
    brief = maintenance.render_brief([_story("solo", "Only one story")],
                                     now=NOW, status=status)
    broken_section = brief.split("## Broken sources", 1)[1].split("##", 1)[0]
    dup_section = brief.split("## Duplicate groups", 1)[1].split("## Stories", 1)[0]
    assert "- None" in broken_section
    assert "- None" in dup_section
    assert "ok: 1 · stale: 1 · broken: 0 · never: 1" in brief


def test_render_brief_defaults_to_feed_status(monkeypatch):
    monkeypatch.setattr(maintenance.feeds, "feed_status",
                        lambda now=None, stale_after_h=None: _status())
    monkeypatch.setattr("singularity_atlas.store.recent_stories",
                        lambda **kwargs: [])
    brief = maintenance.render_brief(now=NOW)
    assert "ok: 1 · stale: 1 · broken: 1 · never: 1" in brief
    assert "## Stories\n- None" in brief


def test_render_brief_survives_store_failure(monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("neo4j down")

    monkeypatch.setattr("singularity_atlas.store.recent_stories", boom)
    brief = maintenance.render_brief(now=NOW, status=_status())
    assert "## Stories\n- None" in brief
    assert "## Feed freshness" in brief
