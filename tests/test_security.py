"""Fixes from the security review of 21 December 2026: Content-Security-Policy, the Knowledge sanitiser, the
connector consent page and the workflow permissions."""
import base64
import hashlib
import re
from datetime import date
from pathlib import Path

from web import build as b

REPO = Path(b.ROOT).parent
INLINE = re.compile(r"<script(?![^>]*\bsrc=)([^>]*)>(.*?)</script>", re.S)


def test_every_page_carries_a_strict_content_security_policy(tmp_path):
    """No inline handlers; scripts only from the site, the build's own inline blocks (by hash) and the sign-up
    widgets; the policy comes before the first script."""
    b.build(tmp_path / "s", [], date(2026, 12, 21))
    root = tmp_path / "s"
    pages = [p for p in root.rglob("*.html") if p.relative_to(root).parts[0] != "assets"]
    assert len(pages) > 30
    for p in pages:
        text = p.read_text()
        m = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', text)
        assert m, p
        policy = m.group(1)
        script_src = next(d for d in policy.split("; ") if d.startswith("script-src "))
        assert "'unsafe-inline'" not in script_src and "'unsafe-eval'" not in script_src, p
        assert "object-src 'none'" in policy and "base-uri 'self'" in policy
        if "<script" in text:
            assert text.index("Content-Security-Policy") < text.index("<script"), p
        assert not re.search(r"<[a-z][^>]*\son[a-z]+=", text), f"inline event handler in {p}"
        for attrs, body in INLINE.findall(text):
            if "application/" in attrs:
                continue
            digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
            assert f"'sha256-{digest}'" in script_src, p


def test_with_csp_hashes_inline_scripts_and_skips_data_blocks():
    page = ('<html><head><meta charset="utf-8"><script>var a = 1;</script>'
            '<script type="application/ld+json">{"x": 1}</script></head></html>')
    out = b.with_csp(page)
    digest = base64.b64encode(hashlib.sha256(b"var a = 1;").digest()).decode()
    assert f"'sha256-{digest}'" in out
    assert out.count("sha256-") == 1
    assert b.with_csp(out) == out          # applied once only


def test_knowledge_reader_sanitises_with_dompurify():
    page = b.knowledge_page()
    assert page.index("purify.min.js") < page.index("knowledge/app.js")
    assert (Path(b.ROOT) / "static" / "knowledge" / "vendor" / "purify.min.js").exists()
    app = (Path(b.ROOT) / "static" / "knowledge" / "app.js").read_text()
    assert "DOMPurify.sanitize(" in app and "function safeUrl(" in app
    assert "esc(i.link)" not in app          # funding links go through safeUrl


def test_connect_page_refuses_frames_and_unknown_hosts_need_typing():
    js = (Path(b.ROOT) / "static" / "connect.js").read_text()
    assert "window.top !== window.self" in js
    assert 'id="cx-confirm"' in js and "confirm:" in js
    for fn in ("radicle-mcp", "pulse-mcp"):
        src = (REPO / "supabase" / "functions" / fn / "index.ts").read_text()
        assert "known: knownReturn(ru)" in src and '"confirm_host"' in src
        assert (REPO / "supabase" / "functions" / fn / "return_hosts.ts").exists()


def test_workflows_are_read_only_unless_a_job_needs_more():
    wf = REPO / ".github" / "workflows"
    for name in ("sync.yml", "health.yml", "sign-in-test.yml"):
        text = (wf / name).read_text()
        top = text[text.index("\npermissions:"):text.index("\njobs:")]
        assert "contents: read" in top and "write" not in top, name
    sync = (wf / "sync.yml").read_text()
    assert sync.count("contents: write") == 1 and sync.count("pages: write") == 1


def test_dependencies_are_locked_with_hashes():
    req = (REPO / "requirements.txt").read_text()
    names = [ln.split("==")[0] for ln in req.splitlines() if re.match(r"^[a-z]", ln)]
    assert {"requests", "psycopg", "pytest", "pillow", "beautifulsoup4"} <= set(names)
    assert all("==" in ln for ln in req.splitlines() if re.match(r"^[a-z]", ln))
    assert req.count("--hash=sha256:") > len(names)


def test_trigger_and_scan_take_the_key():
    trig = (REPO / "supabase" / "functions" / "sync-trigger" / "index.ts").read_text()
    deck = (REPO / "supabase" / "functions" / "deck" / "index.ts").read_text()
    cron = (REPO / "supabase" / "scheduled" / "sync_schedule.sql").read_text()
    for src in (trig, deck):
        assert 'Deno.env.get("TRIGGER_KEY")' in src and "name = 'sfr_trigger_key'" in src
    assert "await keyOk(req, url)" in trig and "claim_dispatch('assembly-scan'" in deck
    assert cron.count("sfr_trigger_key") >= 3
    assert not re.search(r"x-trigger-key',\s*'[^(]", cron)     # the key itself is never in this public file
