"""Aineko View Easter egg: trigger, dismissal, data binding, static export."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"

LIVE_STATE = {
    "si": {
        "si": 61.4,
        "delta": 0.4,
        "epoch": {"index": 1, "name": "Point of Inflexion"},
        "n_stories_24h": 18,
        "countdown": {"days": 6500, "target": "2045-01-01"},
        "vectors": {
            "capability": {"label": "Capability", "score": 70.2, "color": "#00e5ff"},
            "compute": {"label": "Compute", "score": 41.0, "color": "#ff6d00"},
            "capital": {"label": "Capital", "score": 33.1, "color": "#ffd600"},
            "embodiment": {"label": "Embodiment", "score": 22.0, "color": "#00e676"},
            "agency": {"label": "Agency", "score": 55.5, "color": "#d500f9"},
            "security": {"label": "Security", "score": 12.0, "color": "#ff1744"},
            "space": {"label": "Space", "score": 48.8, "color": "#2979ff"},
            "culture": {"label": "Culture", "score": 39.0, "color": "#ffab91"},
        },
    },
    "si_history": [{"ts": "2026-12-20T00:00:00Z", "si": 60.1}, {"ts": "2026-12-21T00:00:00Z", "si": 61.4}],
    "milestone": {"gate": 34, "name": "Point of Inflexion", "first_confirmed": "2026-09-02", "status": "confirmed"},
    "vectors": {
        "capability": {"label": "Capability", "color": "#00e5ff"},
        "compute": {"label": "Compute", "color": "#ff6d00"},
        "capital": {"label": "Capital", "color": "#ffd600"},
        "embodiment": {"label": "Embodiment", "color": "#00e676"},
        "agency": {"label": "Agency", "color": "#d500f9"},
        "security": {"label": "Security", "color": "#ff1744"},
        "space": {"label": "Space", "color": "#2979ff"},
        "culture": {"label": "Culture", "color": "#ffab91"},
    },
    "signals": {
        "capability": [{"id": "s1", "title": "Reasoning model clears a new bench", "url": "https://example.com/a",
                        "source": "test", "source_label": "Test", "published_at": "2026-12-21T12:00:00Z",
                        "entities": [], "summary": ""}],
        "agency": [{"id": "s2", "title": "Open weights agent ships a planner", "url": "https://example.com/b",
                    "source": "test", "source_label": "Test", "published_at": "2026-12-21T11:00:00Z",
                    "entities": [], "summary": ""}],
    },
    "convergence": [{"name": "Helios", "type": "org", "vecs": ["capability", "agency"], "stories": 3, "heat": 9}],
    "brief": {"date": "2026-12-21", "model": "heuristic", "text": "The Singularity Index reads **61.4/100** — Point of Inflexion."},
    "feeds": {},
    "graph": {"stories": 10, "entities": 4, "edges": 12},
    "quotes": [["The innermost loop is always the fastest.", "after Wissner-Gross"]],
    "si_baseline_days": 7,
    "archive_editions": 0,
    "ingest_running": False,
    "on_this_date": None,
}


def test_chrome_and_assets_present():
    html = (WEB / "index.html").read_text()
    assert 'id="aineko"' in html
    assert 'id="aineko-view"' in html
    assert "AINEKO // SUBSTRATE TELEMETRY" in html
    assert 'src="/static/aineko-view.js"' in html
    assert 'src="/static/aineko.svg"' in html
    assert "blink-eyes" in html
    assert html.count('id="aineko-line"') == 1
    assert 'id="aineko-verdict"' in html
    assert (WEB / "aineko-view.js").is_file()
    assert (WEB / "aineko.svg").is_file()
    assert (ROOT / "docs" / "aineko.svg").is_file()


def test_helpers_bind_live_data_and_binary():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    r = subprocess.run([node, str(ROOT / "tests" / "aineko_view_node.js")],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "aineko_view_node ok" in r.stdout


def test_static_export_copies_aineko_assets():
    builder = (ROOT / "scripts" / "build_live_site.py").read_text()
    assert "aineko-view.js" in builder and "aineko.svg" in builder
    publish = (ROOT / "scripts" / "publish_public_site.sh").read_text()
    assert "aineko-view.js" in publish and "aineko.svg" in publish
    assert "aineko-view\\.js" in publish and "aineko\\.svg" in publish


def test_app_feeds_state_into_aineko_view():
    app = (WEB / "app.js").read_text()
    assert "AinekoView.onState(STATE)" in app
    js = (WEB / "aineko-view.js").read_text()
    assert 'SECRET = "aineko"' in js
    assert "Escape" in js
    assert "readTelemetry" in js
    assert "isEditableTarget" in js


class _FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, body: bytes, ctype: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/":
            html = (WEB / "index.html").read_text().replace(
                '<script src="https://unpkg.com/globe.gl@2"></script>',
                "<script>window.Globe=function(){return function(){const api={controls:()=>({autoRotate:false,autoRotateSpeed:0,enableZoom:true}),width(){return api},height(){return api},pointsData(){return api},pointLat(){return api},pointLng(){return api},pointColor(){return api},pointRadius(){return api},pointAltitude(){return api},ringsData(){return api},ringColor(){return api},ringMaxRadius(){return api},ringPropagationSpeed(){return api},ringRepeatPeriod(){return api},arcsData(){return api},arcStartLat(){return api},arcStartLng(){return api},arcEndLat(){return api},arcEndLng(){return api},arcColor(){return api},arcStroke(){return api},arcDashLength(){return api},arcDashGap(){return api},arcDashAnimateTime(){return api},arcAltitudeAutoScale(){return api},arcLabel(){return api},globeImageUrl(){return api},backgroundColor(){return api},showAtmosphere(){return api},atmosphereColor(){return api},atmosphereAltitude(){return api},pointOfView(){return api},pointsMerge(){return api},pointLabel(){return api},onPointClick(){return api}};return api}}</script>",
            )
            self._send(html.encode(), "text/html; charset=utf-8")
            return
        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            target = (WEB / rel).resolve()
            if not str(target).startswith(str(WEB.resolve())) or not target.is_file():
                self._send(b"missing", "text/plain", 404)
                return
            ctype = {".js": "application/javascript", ".css": "text/css", ".svg": "image/svg+xml"}.get(target.suffix, "application/octet-stream")
            self._send(target.read_bytes(), ctype)
            return
        api = {
            "/api/state": LIVE_STATE,
            "/api/globe": {"sites": [], "events": [], "arcs": [], "launches": []},
            "/api/math": {"series": [], "sources": {}, "panels": []},
            "/api/ingest": {"running": False, "last": None},
            "/api/archive/search": {"hits": []},
        }
        if path in api:
            self._send(json.dumps(api[path]).encode(), "application/json")
            return
        self._send(b"{}", "application/json")


@pytest.fixture()
def atlas_page():
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright

    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    url = f"http://{host}:{port}/"
    chrome = shutil.which("google-chrome") or shutil.which("chrome")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, headless=True) if chrome else p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_function("() => document.querySelector('#si-value')?.textContent === '61.4'")
        yield page
        browser.close()
    server.shutdown()


def test_typed_aineko_opens_hud_bound_to_live_state(atlas_page):
    page = atlas_page
    assert page.locator("#aineko-view").is_hidden()
    page.locator("#archive-q").click()
    page.keyboard.type("aineko")
    assert page.locator("#aineko-view").is_hidden()
    page.locator("body").click(position={"x": 20, "y": 200})
    page.keyboard.type("aineko")
    page.wait_for_selector("#aineko-view:not([hidden])")
    assert page.locator("#aineko-si").inner_text() == "61.4"
    assert "61.4" in page.locator("#aineko-human").inner_text()
    assert "Capability" in page.locator("#aineko-vectors").inner_text()
    assert "70.2" in page.locator("#aineko-vectors").inner_text()
    decoded = page.evaluate("() => window.AinekoView.decodeBinaryBlock(document.querySelector('#aineko-binary').textContent)")
    assert decoded == "compute is all you need\0"
    page.keyboard.press("Escape")
    page.wait_for_function("() => document.querySelector('#aineko-view').hidden")
    assert page.locator("#aineko-view").is_hidden()


def test_triple_click_opens_and_icon_click_dismisses(atlas_page):
    page = atlas_page
    page.locator("#aineko").click(click_count=3)
    page.wait_for_selector("#aineko-view:not([hidden])")
    assert page.locator("#aineko-milestone").inner_text().startswith("MILESTONE 34+")
    page.locator("#aineko").click()
    page.wait_for_function("() => document.querySelector('#aineko-view').hidden")
    page.locator("#aineko").click(click_count=3)
    page.wait_for_selector("#aineko-view:not([hidden])")
    page.locator("#aineko-hud-cat").click()
    page.wait_for_function("() => document.querySelector('#aineko-view').hidden")
    page.locator("#aineko").click(click_count=3)
    page.wait_for_selector("#aineko-view:not([hidden])")
    page.locator("#aineko-view-close").click()
    page.wait_for_function("() => document.querySelector('#aineko-view').hidden")
