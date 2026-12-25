"""图标的过滤：认识的才留，其余一律不要。"""

from pathlib import Path

import pytest

from eavekit import Plugin, icon

HEAD = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">'
GOOD = HEAD + '<path d="M4 6h16M4 12.5l3-2"/><g transform="translate(1 2)"><rect x="3" y="4" width="6" height="6" rx="1" fill="var(--eave-accent, currentColor)"/></g></svg>'


def test_good_icon_keeps_its_shape():
    got, bad = icon.look(GOOD)
    assert bad == [] and got.count("<path") == 1 and 'd="M4 6h16M4 12.5l3-2"' in got and "var(--eave-accent, currentColor)" in got
    assert icon.look(got) == (got, [])


@pytest.mark.parametrize("inside", [
    '<script>alert(1)</script>',
    '<style>*{fill:red}</style>',
    '<image href="https://x.example/a.png"/>',
    '<foreignObject><p>x</p></foreignObject>',
    '<use href="#a"/>',
    '<a href="javascript:alert(1)"><path d="M0 0"/></a>',
    "<svg><path d='M0 0'/></svg>",
    '<animate/>',
    '<text>x</text>',
    '文字',
    '<path d="M0 0" onload="x()"/>',
    '<path d="M0 0" ONCLICK="x()"/>',
    '<path d="M0 0" style="fill:url(//x)"/>',
    '<path id="a" d="M0 0"/>',
    '<path class="a" d="M0 0"/>',
    '<path fill="#f00" d="M0 0"/>',
    '<path fill="url(#a)" d="M0 0"/>',
    '<path d="M0 0&quot; onload=&quot;x"/>',
    '<rect width="expression(1)"/>',
    '<x:script xmlns:x="http://www.w3.org/1999/xhtml">1</x:script>',
    '<path xmlns:x="http://www.w3.org/1999/xlink" x:href="y" d="M0 0"/>',
])
def test_anything_else_is_refused(inside):
    got, bad = icon.look(f"{HEAD}{inside}</svg>")
    assert got == "" and bad


@pytest.mark.parametrize("text", [
    "", "<svg", "<p>x</p>",
    '<!DOCTYPE svg [<!ENTITY a "aaaa">]>' + GOOD,
    '<?xml-stylesheet href="x"?>' + GOOD,
    GOOD.replace("24 24", "32 32"),
    GOOD.replace("currentColor", "none"),
    GOOD.replace("M4 6", "M4 6" + " " * 5000),
])
def test_broken_or_wrong_files(text):
    assert icon.clean(text) == ""


def test_the_framework_has_one_too():
    assert icon.of(Plugin()) != ""


def test_plugin_without_icon():
    assert icon.of(object()) == ""


@pytest.mark.parametrize("file", sorted(f for f in (Path(__file__).parent.parent / "docs/icons").glob("*.svg") if not f.stem.endswith("-tile")), ids=lambda f: f.stem)
def test_our_own_icons(file):
    assert icon.look(file.read_text("utf-8"))[1] == []
