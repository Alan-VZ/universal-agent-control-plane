"""Keep standalone and embedded architecture maps structurally valid."""

import re
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


def test_architecture_maps_include_universal_tool_flow():
    standalone = (ROOT / "docs/universal-agent-control-plane.svg").read_text(
        encoding="utf-8"
    )
    html = (ROOT / "docs/universal-agent-control-plane.html").read_text(
        encoding="utf-8"
    )
    embedded = re.search(r"<svg\b.*?</svg>", html, re.DOTALL).group(0)
    for source in (standalone, embedded):
        svg = ElementTree.fromstring(source)
        ids = [element.attrib["id"] for element in svg.iter() if "id" in element.attrib]
        assert len(ids) == len(set(ids))
        for reference in re.findall(r"url\(#([^)]*)\)", source):
            assert reference in ids
        text = " ".join(svg.itertext())
        assert "UACP ToolGateway" in text and "safe replay" in text
        assert svg.attrib["viewBox"] == "0 0 1280 1020"
    assert "github.com/Alan-VZ/universal-agent-control-plane/blob/main/docs/tool-gateway.md" in html


def test_architecture_presentation_separates_current_and_planned():
    standalone = (ROOT / "docs/universal-agent-control-plane.svg").read_text(
        encoding="utf-8"
    )
    html = (ROOT / "docs/universal-agent-control-plane.html").read_text(
        encoding="utf-8"
    )
    for text in (standalone, html):
        assert "independent consumers" in text.lower()
        assert "Playpen" in text or "other agent hosts" in text

    assert "Implemented" in html
    assert "Planned" in html
    assert "UACP_UMBILICAL.md" in html
    assert "UACP_COMPONENT_LIFECYCLE.md" in html
    assert "universal-agent-control-plane.svg" in html
    assert 'data-scale="1">Fit</button>' in html
    assert 'map.style.width =' in html
    assert '"100%"' in html
