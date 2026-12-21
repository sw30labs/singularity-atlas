#!/bin/bash
# Publish the Singularity Atlas public site to the publish-only repo
# (sw30labs/singularity-atlas-site), served by Cloudflare Pages.
#
# One-way push of static files only. Nothing on the internet connects back to this Mac.
# Never ships ref/, loop_issues, the private data/ dir, *.zip, or anything from export_graph.sh.
#
# Layout of the site repo after each run (live mode = scripts/build_live_site.py present):
#   /index.html /app.js /aineko-view.js /style.css /favicon.svg /aineko.svg /static-shim.js   <- interactive Atlas (static)
#   /data/{state,globe,entities,math}.json /data/{graph,archive-entity}/<slug>.json   <- baked API data
#   /vendor/{globe.gl.min.js,earth-night.jpg}                      <- pinned, vendored
#   /snapshot.json                                                 <- latest slim snapshot (monitoring)
#   /board/{index.html,board.png}                                  <- today's screenshot board
#   /YYYY-MM-DD/{index.html,snapshot.json,board.png}               <- dated board archive
#   /archive/index.html  /_headers  /robots.txt  /404.html
# Without build_live_site.py it falls back to the board-only layout (board at /).
#
# Env: ATLAS_SITE_BRANCH (default main; e.g. "preview" for a Pages preview deploy),
#      ATLAS_NO_PUSH=1 (commit locally only), ATLAS_FROM_COMMIT=<sha> (backfill one day).
set -euo pipefail

SRC="${ATLAS_SRC_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"   # private working repo (source of truth)
SITE="${ATLAS_SITE_DIR:-$HOME/REPOS/singularity-atlas-site}"  # clone of the publish-only repo
SITE_REMOTE="git@github-atlas-site:sw30labs/singularity-atlas-site.git"  # ssh alias -> deploy key
BRANCH="${ATLAS_SITE_BRANCH:-main}"
case "$BRANCH" in *[!A-Za-z0-9._/-]*|"") echo "bad ATLAS_SITE_BRANCH" >&2; exit 1;; esac
# Local dashboard to build from. Loopback only (default http://127.0.0.1:8055); a different
# port lets a dry run (ATLAS_NO_PUSH=1) build from a second, worktree-local server.
API="${ATLAS_API:-http://127.0.0.1:8055}"
case "$API" in http://127.0.0.1:[0-9]*|http://localhost:[0-9]*) ;; *) echo "ATLAS_API must be loopback" >&2; exit 1;; esac
export ATLAS_API="$API"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
# Never prompt under launchd: the deploy key has no passphrase and needs no agent.
export GIT_SSH_COMMAND="ssh -o BatchMode=yes -o IdentitiesOnly=yes"
export GIT_TERMINAL_PROMPT=0
LOGDIR="$HOME/Library/Logs/singularity-atlas"
mkdir -p "$LOGDIR"
stamp() { date '+%Y-%m-%d %H:%M:%S %Z'; }
DAY=$(TZ=America/New_York date '+%Y-%m-%d')

echo "$(stamp) start publish_public_site ($DAY, branch $BRANCH)"

BUILD=$(mktemp -d "${TMPDIR:-/tmp}/atlas-build.XXXXXX")
MILESTONE_JSON="$BUILD.milestone.json"     # outside the build tree: never published as a file
trap 'rm -rf "$BUILD" "$MILESTONE_JSON"' EXIT
cd "$SRC"
if [ -n "${ATLAS_FROM_COMMIT:-}" ]; then
  # Backfill mode: take the 3 public files exactly as committed in the old docs/ publishing.
  for f in index.html snapshot.json board.png; do git show "${ATLAS_FROM_COMMIT}:docs/$f" > "$BUILD/$f"; done
  DAY=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['generated_et'][:10])" "$BUILD/snapshot.json")
  echo "$(stamp) backfill from ${ATLAS_FROM_COMMIT} as ${DAY}"
else
# ---------------------------------------------------------------- 1. backend up (local only)
if [ "$API" = "http://127.0.0.1:8055" ] && ! curl -sf --max-time 3 "$API/" >/dev/null; then
  echo "$(stamp) uvicorn down — restarting (bound to 127.0.0.1 only)"
  /usr/bin/screen -dmS singularity-atlas bash -lc "cd '$SRC' && exec uv run uvicorn singularity_atlas.api:app --host 127.0.0.1 --port 8055"
  for i in $(seq 1 15); do
    sleep 2
    curl -sf --max-time 3 "$API/api/state" >/dev/null && break
  done
fi
curl -sf --max-time 15 "$API/api/state" >/dev/null || {
  echo "$(stamp) FAIL: /api/state not ready" >&2; exit 1; }

# ---------------------------------------------------------------- 2. build into a private temp dir

# A freshly restarted uvicorn runs its startup pipeline, which writes today's brief ~30-60s later.
# Wait (max ~3 min) for it so the board doesn't show yesterday's brief. Read-only polling.
TODAY_UTC=$(date -u '+%Y-%m-%d')
for i in $(seq 1 36); do
  BD=$(curl -sf --max-time 5 "$API/api/state" | python3 -c "import json,sys;print((json.load(sys.stdin).get('brief') or {}).get('date') or '')" 2>/dev/null || true)
  [ "$BD" = "$TODAY_UTC" ] && break
  sleep 5
done
echo "$(stamp) brief date: ${BD:-none} (today UTC ${TODAY_UTC})"

# Math-problems-solved feeds (ADR 0015): refresh data/math.json from the three public feeds.
# Local fetch only; on failure the cached copy is used, and the build falls back to it either way.
uv run python -m singularity_atlas.math_feeds || echo "$(stamp) math feeds refresh skipped (using cached data/math.json)"

# Singularity milestone (ADR 0016): update the latch from data/ files and keep the view as a
# fallback for a backend started before this code existed (it has no milestone field).
if uv run python -m singularity_atlas.milestone sync > "$MILESTONE_JSON" 2>/dev/null; then
  export ATLAS_MILESTONE_FILE="$MILESTONE_JSON"
else
  echo "$(stamp) milestone sync skipped (badge falls back to the backend's value)"
fi

# Export straight into the build dir when the exporter supports --out (keeps docs/ untouched);
# older exporter versions only write docs/, so fall back to copying from there.
if grep -q -- '"--out"' scripts/export_public_snapshot.py; then
  uv run python scripts/export_public_snapshot.py --out "$BUILD"
else
  uv run python scripts/export_public_snapshot.py
  cp docs/index.html docs/snapshot.json "$BUILD/"
fi

BOARD_OUT="$BUILD/board.png" uv run --with playwright python - <<'PY' || echo "$(stamp) board.png capture skipped"
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
OUT = Path(os.environ["BOARD_OUT"])
URL = os.environ["ATLAS_API"] + "/?demo=1"
with sync_playwright() as p:
    browser = p.chromium.launch(
        channel="chrome", headless=True,
        args=["--ignore-gpu-blocklist","--enable-webgl","--use-gl=angle","--use-angle=metal","--hide-scrollbars"],
    )
    page = browser.new_page(viewport={"width":1440,"height":900}, device_scale_factor=1)
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_selector("#globe canvas", timeout=30_000)
    page.wait_for_function("() => document.querySelector('#si-value')?.textContent !== '—'", timeout=30_000)
    page.wait_for_timeout(3500)
    page.screenshot(path=str(OUT), type="png")
    browser.close()
print("board.png", OUT.stat().st_size)
PY
# If the capture failed, fall back to yesterday's latest board so the page isn't broken.
[ -s "$BUILD/board.png" ] || { [ -s "$SITE/board.png" ] && cp "$SITE/board.png" "$BUILD/board.png"; }

fi

# ---------------------------------------------------------------- 2b. live app (static, backend-free)
LIVE=0
if [ -z "${ATLAS_FROM_COMMIT:-}" ] && [ -f "$SRC/scripts/build_live_site.py" ]; then
  python3 "$SRC/scripts/build_live_site.py" "$BUILD/live" --api "$API"
  LIVE=1
fi

# ---------------------------------------------------------------- 3. guardrails on the build
# Allowlist (top level of the build): the board files, plus live/ when built.
ALLOWED="board.png index.html snapshot.json live"
for f in "$BUILD"/*; do
  b=$(basename "$f")
  case " $ALLOWED " in *" $b "*) ;; *) echo "$(stamp) FAIL: unexpected file in build: $b" >&2; exit 1;; esac
done
python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$BUILD/snapshot.json" || {
  echo "$(stamp) FAIL: snapshot.json is not valid JSON" >&2; exit 1; }
for f in index.html snapshot.json; do
  sz=$(stat -f%z "$BUILD/$f"); [ "$sz" -lt 1000000 ] || { echo "$(stamp) FAIL: $f too large ($sz)" >&2; exit 1; }
done
# Leak scan over every text file we ship (vendor/ is checked by pinned sha256 in the builder instead).
LEAK_RE="$HOME"'|/Users/[A-Za-z0-9._-]+/|spidersacstudio|loop_issues|innermost-loop-markdown|ALL_ISSUES\.md|Accelerando\.md|BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_|sk-[A-Za-z0-9]{20,}|NEO4J_PASSWORD|neo4j://|bolt://|epoch-benchmarks-staging-private|inspect_ai_logs|qwen[0-9.]*:[0-9a-z]|fonts\.googleapis\.com|fonts\.gstatic\.com'
if find "$BUILD" -type f \( -name '*.html' -o -name '*.json' -o -name '*.js' -o -name '*.css' \) -not -path '*/vendor/*' -print0 | \
     xargs -0 grep -EIl "$LEAK_RE" >&2; then
  echo "$(stamp) FAIL: leak scan matched (files above) — refusing to publish" >&2; exit 1
fi
# Warn-only: news headlines may legitimately mention UBS; this project must never be presented as UBS work.
grep -rIl 'UBS' "$BUILD" --include='*.json' --include='*.html' >/dev/null 2>&1 && echo "$(stamp) WARN: 'UBS' appears in public data (news mention?) — review" >&2 || true
# Structural scan of the baked data: size caps, and no corpus-bearing fields.
# Allowed: story "summary" (RSS/arXiv excerpts) and the brief's own "text". Never: snippet, description,
# any other "text"/"body"/"content" field.
if [ "$LIVE" = 1 ]; then
python3 - "$BUILD/live" <<'PY' || { echo "$(stamp) FAIL: live data scan" >&2; exit 1; }
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
CAPS = {"data/state.json": 400_000, "data/globe.json": 200_000, "data/entities.json": 20_000, "data/math.json": 200_000,
        "index.html": 50_000, "app.js": 100_000, "aineko-view.js": 40_000, "style.css": 60_000,
        "static-shim.js": 10_000, "favicon.svg": 10_000, "aineko.svg": 10_000}
DIR_CAPS = {"data/graph": 60_000, "data/archive-entity": 20_000}
FORBIDDEN = {"snippet", "description", "body", "content", "markdown", "html"}
ALLOWED_FILES = set(CAPS) | {"vendor/globe.gl.min.js", "vendor/earth-night.jpg"}
bad = []
for f in sorted(p for p in root.rglob("*") if p.is_file()):
    rel = f.relative_to(root).as_posix(); size = f.stat().st_size
    parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
    if rel in CAPS:
        cap = CAPS[rel]
    elif parent in DIR_CAPS and rel.endswith(".json"):
        cap = DIR_CAPS[parent]
    elif rel in ALLOWED_FILES:
        cap = 3_000_000
    else:
        bad.append(f"not allowlisted: {rel}"); continue
    if size > cap: bad.append(f"too large: {rel} {size} > {cap}")
    if not rel.endswith(".json"): continue
    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                kp = f"{path}.{k}"
                if k in FORBIDDEN and v not in (None, "", []):
                    bad.append(f"forbidden field {rel}:{kp}")
                if k == "text" and kp not in (".brief.text",) and v not in (None, ""):
                    bad.append(f"unexpected text field {rel}:{kp}")
                walk(v, kp)
        elif isinstance(o, list):
            for v in o: walk(v, path + "[]")
    walk(json.loads(f.read_text()), "")
mp = root / "data/math.json"
if mp.exists():                          # ADR 0015: every point links to an https source; series name one
    m = json.loads(mp.read_text())
    for s in m.get("series") or []:
        if not str(s.get("src") or "").startswith("https://"):
            bad.append(f"math series {s.get('id')} has no https source")
        for pt in s.get("points") or []:
            if not str(pt.get("url") or "").startswith("https://") or not pt.get("ref"):
                bad.append(f"math point {s.get('id')} {pt.get('d')} lacks url/ref"); break
st = json.loads((root / "data/state.json").read_text())
if (st.get("llm") or {}).get("preferred") or (st.get("llm") or {}).get("active"):
    bad.append("state.llm exposes a model name")
ms = st.get("milestone")   # ADR 0016: whitelisted milestone only, never ledger internals
if ms is not None:
    extra = set(ms) - {"gate", "name", "first_confirmed", "status", "formula_version", "evidence_hash", "rule", "gates"}
    if extra or ms.get("status") not in ("none", "confirmed", "under_review"):
        bad.append(f"state.milestone unexpected fields/status: {sorted(extra)} {ms.get('status')}")
if bad:
    print("\n".join(bad), file=sys.stderr); sys.exit(1)
print("live data scan ok:", sum(1 for _ in root.rglob("*.json")), "json files")
PY
fi

# ---------------------------------------------------------------- 4. assemble site tree
if [ ! -d "$SITE/.git" ]; then
  git clone -q "$SITE_REMOTE" "$SITE" 2>/dev/null || { mkdir -p "$SITE"; git -C "$SITE" init -q -b "$BRANCH"; git -C "$SITE" remote add origin "$SITE_REMOTE"; }
fi
cd "$SITE"
git remote set-url origin "$SITE_REMOTE"
# Sync to the remote (the site repo is publish-only, so local edits are discarded).
# A branch that doesn't exist yet on the remote (e.g. a first "preview") starts from origin/main.
if git ls-remote --exit-code origin "$BRANCH" >/dev/null 2>&1; then
  git fetch -q origin "$BRANCH" && git checkout -q -B "$BRANCH" "origin/$BRANCH" && git reset -q --hard "origin/$BRANCH"
elif git ls-remote --exit-code origin main >/dev/null 2>&1; then
  git fetch -q origin main && git checkout -q -B "$BRANCH" origin/main && git reset -q --hard origin/main
fi

BOARD_INC=(--include='index.html' --include='snapshot.json' --include='board.png' --exclude='*')
# dated archive (overwrite only today's folder; older days are never touched)
mkdir -p "$SITE/$DAY"
rsync -a --checksum "${BOARD_INC[@]}" "$BUILD/" "$SITE/$DAY/"
# latest slim snapshot at the root in both modes (monitoring reads /snapshot.json)
cp "$BUILD/snapshot.json" "$SITE/snapshot.json"
if [ "$LIVE" = 1 ]; then
  mkdir -p "$SITE/board"
  cp "$BUILD/index.html" "$SITE/board/index.html"
  [ -s "$BUILD/board.png" ] && cp "$BUILD/board.png" "$SITE/board/board.png"
  rm -f "$SITE/board.png"
  rm -rf "$SITE/data" "$SITE/vendor"            # replaced wholesale each run (entities change daily)
  rsync -a --checksum "$BUILD/live/" "$SITE/"
else
  rsync -a --checksum "${BOARD_INC[@]}" "$BUILD/" "$SITE/"
fi

# archive index (regenerated from the folders present)
mkdir -p "$SITE/archive"
python3 - "$SITE" <<'PY'
import json, re, sys, html
from pathlib import Path
site = Path(sys.argv[1])
days = sorted((d.name for d in site.iterdir() if d.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name)), reverse=True)
rows = []
for d in days:
    si = "—"
    try:
        s = json.loads((site / d / "snapshot.json").read_text())
        v = s.get("si"); si = v.get("value", v) if isinstance(v, dict) else v
    except Exception:
        pass
    rows.append(f'<li><a href="../{d}/">{d}</a> <span class="si">SI {html.escape(str(si))}</span></li>')
(site / "archive" / "index.html").write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Singularity Atlas — archive</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:40rem;margin:3rem auto;padding:0 1rem;background:#0b0d10;color:#e6e6e6}}
a{{color:#7cc4ff}}li{{margin:.3rem 0}}.si{{color:#999;font-family:ui-monospace,monospace;margin-left:.6rem}}</style></head>
<body><h1>Singularity Atlas — daily boards</h1><p><a href="../">Live atlas</a> · <a href="../board/">Today's board</a></p><ul>
{chr(10).join(rows)}
</ul>
<footer style="margin-top:2rem;color:#999;font-size:.85rem"><a href="https://github.com/sw30labs/singularity-atlas" target="_blank" rel="noopener noreferrer">GitHub ↗</a> · <a href="https://github.com/sw30labs/singularity-atlas#run-your-own" target="_blank" rel="noopener noreferrer">Run your own copy</a> (code Apache-2.0; bring your own corpus)</footer>
</body></html>
""")
print("archive days:", len(days))
PY

# static chrome (written once; harmless to rewrite)
cat > "$SITE/_headers" <<'H'
/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=()
  Content-Security-Policy: default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data: blob:; connect-src 'self' https://cloudflareinsights.com; worker-src 'none'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'none'
/vendor/*
  Cache-Control: public, max-age=31536000, immutable
/data/*
  Cache-Control: public, max-age=300
/snapshot.json
  Cache-Control: public, max-age=300
/:day/snapshot.json
  Cache-Control: public, max-age=86400
H
cat > "$SITE/404.html" <<'NF'
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Not found · The Singularity Atlas</title>
  <meta name="robots" content="noindex" />
  <style>
    :root { --paper:#f5f5f5; --ink:#2d3142; --muted:#4f5d75; --accent:#eb6c36;
      --sans:system-ui,-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif;
      --serif:'Iowan Old Style','Palatino Linotype',Palatino,Georgia,'Times New Roman',serif;
      --mono:ui-monospace,'SF Mono',Menlo,Consolas,monospace; }
    * { box-sizing:border-box; margin:0; padding:0; }
    body { font-family:var(--sans); background:var(--paper); color:var(--ink); line-height:1.5; }
    main { max-width:42rem; margin:0 auto; padding:5rem 1.5rem; }
    .eyebrow { font-family:var(--mono); font-size:.68rem; letter-spacing:.16em; text-transform:uppercase; color:var(--muted); }
    .code { font-family:var(--serif); font-size:6rem; line-height:1; color:var(--accent); margin:.6rem 0 .4rem; }
    h1 { font-family:var(--serif); font-size:2rem; font-weight:400; margin-bottom:.6rem; }
    p { color:var(--muted); margin:.5rem 0; }
    nav { margin-top:1.6rem; font-family:var(--mono); font-size:.85rem; }
    a { color:var(--accent); text-decoration:none; margin-right:1.4rem; }
    a:hover { text-decoration:underline; }
  </style>
</head>
<body>
  <main>
    <div class="eyebrow">The Singularity Atlas</div>
    <div class="code">404</div>
    <h1>Nothing at this coordinate.</h1>
    <p>This page doesn't exist. The site holds the live atlas, today's board and the dated archive.</p>
    <nav><a href="/">Live atlas</a><a href="/board/">Today's board</a><a href="/archive/">Archive</a></nav>
  </main>
</body>
</html>
NF
[ -f "$SITE/robots.txt" ] || printf 'User-agent: *\nAllow: /\n' > "$SITE/robots.txt"

# Dated snapshots published before 2026-10-16 carried "llm" (with the local model name) and a raw brief.model;
# scrub them in place (idempotent), then leak-scan the whole tree, not just today's build.
python3 - "$SITE" <<'PY'
import json, sys
from pathlib import Path
for f in sorted(Path(sys.argv[1]).glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]/snapshot.json")):
    d = json.loads(f.read_text()); changed = False
    if "llm" in d:                       # no LLM/model info in public snapshots at all
        del d["llm"]; changed = True
    br = d.get("brief")
    if isinstance(br, dict) and br.get("model") not in (None, "heuristic", "local LLM"):
        br["model"] = "local LLM"; changed = True
    if changed:
        f.write_text(json.dumps(d, indent=2) + "\n"); print("scrubbed", f.parent.name + "/snapshot.json")
# Older dated board pages linked Google Fonts; drop those tags (the CSS falls back to system fonts).
import re
for f in sorted(Path(sys.argv[1]).glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]/index.html")):
    h = f.read_text()
    h2 = re.sub(r'[ \t]*<link[^>]+fonts\.(googleapis|gstatic)\.com[^>]*>\n?', "", h)
    if h2 != h:
        f.write_text(h2); print("scrubbed fonts", f.parent.name + "/index.html")
PY
if find "$SITE" -path "$SITE/.git" -prune -o -type f \( -name '*.html' -o -name '*.json' -o -name '*.js' -o -name '*.css' \) -not -path '*/vendor/*' -print0 | \
     xargs -0 grep -EIl "$LEAK_RE" >&2; then
  echo "$(stamp) FAIL: leak scan matched in site tree (files above) — refusing to publish" >&2; exit 1
fi

# Final allowlist check over the whole site tree (excluding .git).
BAD=$(find "$SITE" -path "$SITE/.git" -prune -o -type f -print | sed "s|^$SITE/||" | \
      grep -Ev '^(index\.html|snapshot\.json|board\.png|app\.js|aineko-view\.js|style\.css|favicon\.svg|aineko\.svg|static-shim\.js|_headers|robots\.txt|404\.html|README\.md|archive/index\.html|board/(index\.html|board\.png)|vendor/(globe\.gl\.min\.js|earth-night\.jpg)|data/(state|globe|entities|math)\.json|data/(graph|archive-entity)/[a-z0-9-]+\.json|[0-9]{4}-[0-9]{2}-[0-9]{2}/(index\.html|snapshot\.json|board\.png))$' || true)
[ -z "$BAD" ] || { echo "$(stamp) FAIL: non-allowlisted files in site repo:"$'\n'"$BAD" >&2; exit 1; }

# ---------------------------------------------------------------- 5. commit + push (site repo only)
git add -A .
if git rev-parse -q --verify HEAD >/dev/null && git diff --cached --quiet; then
  echo "$(stamp) no site changes — nothing to push"; exit 0
fi
git -c user.name="Atlas publisher" -c user.email="atlas-publisher@users.noreply.github.com" \
    commit -q -m "Publish 24h public snapshot ${DAY}$([ "$LIVE" = 1 ] && echo " (live atlas)")"
if [ "${ATLAS_NO_PUSH:-0}" = "1" ]; then
  echo "$(stamp) ATLAS_NO_PUSH=1 — committed locally $(git rev-parse --short HEAD), not pushed"; exit 0
fi
git push origin "$BRANCH"
echo "$(stamp) pushed site $(git rev-parse --short HEAD)"
