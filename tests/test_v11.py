"""Tests for v1.1 features: responsive shell, promise carried forward, day tally, UX polish."""
from __future__ import annotations

from pathlib import Path


def test_responsive_two_pane_shell_present() -> None:
    html = Path("app/static/index.html").read_text(encoding="utf-8")
    css = Path("app/static/styles.css").read_text(encoding="utf-8")
    js = Path("app/static/app.js").read_text(encoding="utf-8")
    assert 'id="pane-list"' in html and 'id="pane-detail"' in html
    assert "@media (min-width: 600px)" in css
    assert "@media (min-width: 1024px)" in css
    assert "max-width: 1200px" in css
    assert "grid-template-columns:" in css
    assert "isWide()" in js
