"""Unit tests for the minimal markdown renderer used in rationale + reports."""
from __future__ import annotations

from app.web.markdown import markdown_to_html


def test_headings_and_lists():
    md = "## Title\n\n- one\n- two\n\nparagraph"
    html = markdown_to_html(md)
    assert "<h3>Title</h3>" in html
    assert "<ul>" in html
    assert "<li>one</li>" in html
    assert "<p>paragraph</p>" in html


def test_escaping():
    html = markdown_to_html("x <script>alert(1)</script>")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_empty():
    assert markdown_to_html("") == ""
    assert markdown_to_html(None) == ""
