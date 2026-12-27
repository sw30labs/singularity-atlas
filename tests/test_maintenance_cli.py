"""Offline tests for the maintenance review CLI."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from singularity_atlas import maintenance


def test_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        maintenance.main(["--help"])
    assert exc.value.code == 0
    assert "--out" in capsys.readouterr().out


def test_cli_prints_brief(monkeypatch, capsys):
    monkeypatch.setattr(maintenance, "render_brief", lambda: "# Brief\n")
    assert maintenance.main([]) == 0
    assert capsys.readouterr().out == "# Brief\n"


def test_cli_writes_out(monkeypatch, tmp_path):
    monkeypatch.setattr(maintenance, "render_brief", lambda: "# Brief\n")
    out = tmp_path / "brief.md"
    assert maintenance.main(["--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == "# Brief\n"


def test_rendered_brief_has_sections_and_https_links():
    now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    status = {
        "feed-a": {"id": "feed-a", "label": "Feed A", "status": "ok",
                   "age_h": 0.5, "items": 3, "error": None},
        "feed-b": {"id": "feed-b", "label": "Feed B", "status": "broken",
                   "age_h": None, "items": 0, "error": "timeout"},
    }
    stories = [
        {"title": "Same Story", "url": "https://example.com/a",
         "source_label": "Feed A", "published_at": "2026-12-27T10:00:00+00:00"},
        {"title": "Same Story", "url": "https://example.com/b",
         "source_label": "Feed B", "published_at": "2026-12-27T11:00:00+00:00"},
        {"title": "Other Story", "url": "https://example.com/c",
         "source_label": "Feed A", "published_at": "2026-12-27T09:00:00+00:00"},
    ]
    brief = maintenance.render_brief(stories=stories, now=now, status=status)
    assert "## Feed freshness" in brief
    assert "## Broken sources" in brief
    assert "## Duplicate groups" in brief
    assert "## Stories" in brief
    assert "https://example.com/a" in brief
    assert "https://example.com/b" in brief
    assert "https://example.com/c" in brief
    assert "feed-b" in brief
    assert "Same Story" in brief
