"""Read-only maintenance review for the atlas.

Groups duplicate stories by normalized title and renders a short markdown
review brief covering feed freshness, broken sources, duplicate groups and
per-story source links.

Nothing here writes to disk, the graph, or the network. Feed freshness comes
from ``feeds.feed_status()``; stories are passed in explicitly, or read from
the store when available (any failure degrades to an empty list, never an
exception).
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import config, feeds

_WS_RE = re.compile(r"\s+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def normalize_title(title: str | None) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    t = html.unescape(title or "").lower()
    t = _NON_ALNUM_RE.sub(" ", t)
    return _WS_RE.sub(" ", t).strip()


def group_duplicates(stories: list[dict] | None) -> list[dict]:
    """Groups of 2+ stories sharing a normalized title.

    Returns ``[{"key", "title", "count", "stories"}]``, largest group first,
    ties broken by key. Stories keep their input order within a group.
    """
    groups: dict[str, list[dict]] = {}
    for story in stories or []:
        key = normalize_title(story.get("title"))
        if not key:
            continue
        groups.setdefault(key, []).append(story)
    out = []
    for key, members in groups.items():
        if len(members) < 2:
            continue
        out.append({"key": key, "title": members[0].get("title") or key,
                    "count": len(members), "stories": members})
    out.sort(key=lambda g: (-g["count"], g["key"]))
    return out


def broken_sources(status: dict[str, dict] | None) -> list[dict]:
    """Feeds whose last fetch failed, sorted by id."""
    return sorted(
        (e for e in (status or {}).values() if e.get("status") == "broken"),
        key=lambda e: e.get("id", ""),
    )


def _md_text(s: str) -> str:
    return str(s).replace("[", "\\[").replace("]", "\\]")


def _story_line(story: dict) -> str:
    title = story.get("title") or "(untitled)"
    url = story.get("url") or ""
    source = story.get("source_label") or story.get("source") or "unknown source"
    published = (story.get("published_at") or "")[:10]
    link = f"[{_md_text(title)}]({url})" if url else _md_text(title)
    suffix = f" · {published}" if published else ""
    return f"- {link} — {source}{suffix}"


def _freshness_lines(status: dict[str, dict]) -> list[str]:
    counts = {"ok": 0, "stale": 0, "broken": 0, "never": 0}
    for e in status.values():
        counts[e.get("status", "never")] = counts.get(e.get("status", "never"), 0) + 1
    lines = [f"- ok: {counts['ok']} · stale: {counts['stale']} · "
             f"broken: {counts['broken']} · never: {counts['never']}"]
    for feed_id in sorted(status):
        e = status[feed_id]
        age = e.get("age_h")
        age_s = f"{age:.1f}h" if isinstance(age, (int, float)) else "—"
        err = f" · error: {e['error']}" if e.get("error") else ""
        lines.append(f"- `{feed_id}` ({e.get('label', feed_id)}): "
                     f"{e.get('status', 'never')} · age {age_s} · "
                     f"{e.get('items', 0)} items{err}")
    return lines


def _load_recent_stories() -> list[dict]:
    try:
        from . import store
        return store.recent_stories(hours=config.SIGNAL_WINDOW_H,
                                    limit=config.BRIEF_TOP_N) or []
    except Exception:
        return []


def render_brief(stories: list[dict] | None = None, *,
                 now: datetime | None = None,
                 stale_after_h: float | None = None,
                 status: dict[str, dict] | None = None) -> str:
    """Render the maintenance review as markdown.

    ``stories`` defaults to the store's recent stories (empty on any failure);
    ``status`` defaults to ``feeds.feed_status(now, stale_after_h)``.
    """
    now = now or datetime.now(timezone.utc)
    if status is None:
        status = feeds.feed_status(now=now, stale_after_h=stale_after_h)
    if stories is None:
        stories = _load_recent_stories()

    dups = group_duplicates(stories)
    broken = broken_sources(status)

    lines = [f"# Maintenance review — {now:%Y-%m-%d %H:%M} UTC", ""]

    lines.append("## Feed freshness")
    lines.extend(_freshness_lines(status))
    lines.append("")

    lines.append("## Broken sources")
    if broken:
        for e in broken:
            lines.append(f"- `{e.get('id')}` ({e.get('label', e.get('id'))}): "
                         f"{e.get('error') or 'last fetch failed'}")
    else:
        lines.append("- None")
    lines.append("")

    lines.append("## Duplicate groups")
    if dups:
        for g in dups:
            lines.append(f"### {_md_text(g['title'])} ({g['count']} stories)")
            for s in g["stories"]:
                lines.append(_story_line(s))
    else:
        lines.append("- None")
    lines.append("")

    lines.append("## Stories")
    if stories:
        for s in stories:
            lines.append(_story_line(s))
    else:
        lines.append("- None")

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: print or write the maintenance review brief."""
    parser = argparse.ArgumentParser(
        prog="python -m singularity_atlas.maintenance",
        description="Render the read-only maintenance review brief as markdown.",
    )
    parser.add_argument(
        "--out",
        metavar="PATH",
        help="write the brief to PATH instead of stdout",
    )
    args = parser.parse_args(argv)
    brief = render_brief()
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(brief, encoding="utf-8")
    else:
        sys.stdout.write(brief)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
