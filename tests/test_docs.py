"""文档跟着代码走：例子能跑，链接都在，公开的名字和报错都写了。"""

import ast
import dataclasses
import inspect
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import eavekit
from eavekit import Host, Kit, Plugin, check, i18n, icon

ROOT = Path(__file__).parent.parent
sys.path.append(str(ROOT / "examples"))
PAGES = [ROOT / "README.md", ROOT / "README.en.md", ROOT / "PROTOCOL.md", ROOT / "PROTOCOL.en.md", ROOT / "CHANGELOG.md",
         *(p for where in ("protocol", "protocol/en", "docs", "docs/en", "examples") for p in sorted((ROOT / where).glob("*.md")))]
FENCE = re.compile(r"^(`{3,})(\w*)\n(.*?)^\1$", re.M | re.S)
PIECE = "<!-- 片段 -->\n"  # 写在前面，说明这一段单独跑不了


def title(page: Path) -> str:
    return str(page.relative_to(ROOT))


def blocks(page: Path, kind: str = "python") -> list[str]:
    text = page.read_text("utf-8")
    return [m[3] for m in FENCE.finditer(text) if m[2] == kind and not text[: m.start()].endswith(PIECE)]


def prose(page: Path) -> str:
    return FENCE.sub("", page.read_text("utf-8"))


@pytest.mark.parametrize("page", [p for p in PAGES if p.name not in ("PROTOCOL.md", "PROTOCOL.en.md", "notes.md") and blocks(p)], ids=title)
def test_examples_run(page, tmp_path):
    """同一页的按先后接成一个程序。头一行是「# 文件夹/文件.py」的，单独存成那个文件。"""
    main = []
    for code in blocks(page):
        if m := re.match(r"# (\S+/\S+\.py)\n", code):
            file = tmp_path / m[1]
            file.parent.mkdir(exist_ok=True)
            file.write_text(code, "utf-8")
        else:
            main.append(code)
    file = tmp_path / "test_page.py"
    file.write_text("\n\n".join(main), "utf-8")
    how = ["-m", "pytest", "-q", "-p", "no:cacheprovider"] if "\ndef test_" in file.read_text("utf-8") else []
    env = {**os.environ, "PYTHONPATH": f"{tmp_path}{os.pathsep}{ROOT / 'examples'}", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, "-W", "ignore", *how, str(file)], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="没有装 node")
@pytest.mark.parametrize("page", [p for p in PAGES if blocks(p, "js")], ids=title)
def test_front_examples_run(page, tmp_path):
    """引用了站点自己页面的（./ 开头），这里没有那些文件，只查写法。"""
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules/eavekit-web").symlink_to(ROOT / "web")
    for i, code in enumerate(blocks(page, "js")):
        file = tmp_path / f"{i}.mjs"
        file.write_text(code, "utf-8")
        done = subprocess.run(["node", *(["--check"] if "'./" in code else []), str(file)], capture_output=True, text=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr


def anchors(page: Path) -> set[str]:
    """GitHub 给标题起的锚点：小写，去掉标点，空格换成横线。"""
    heads = re.findall(r"^#+ +(.+?) *$", prose(page), re.M)
    return {re.sub(r"[^\w\- ]", "", re.sub(r"\[(.+?)\]\(.+?\)", r"\1", h).lower()).replace(" ", "-") for h in heads}


@pytest.mark.parametrize("page", PAGES, ids=title)
def test_links_are_there(page):
    bad = []
    for link in re.findall(r"\]\(([^)\s]+)\)|(?:src|href)=\"([^\"]+)\"", prose(page)):
        where, _, anchor = (link[0] or link[1]).partition("#")
        if "://" in where:
            continue
        to = (page.parent / where).resolve() if where else page
        if not to.exists() or anchor and anchor not in anchors(to):
            bad.append(link[0] or link[1])
    assert bad == []


ENGLISH = [*((ROOT / f"{n}.en.md", ROOT / f"{n}.md") for n in ("README", "PROTOCOL")),
           *((p, ROOT / where / p.name) for where in ("docs", "protocol") for p in sorted((ROOT / where / "en").glob("*.md")))]


@pytest.mark.parametrize("page,source", ENGLISH, ids=lambda p: title(p))
def test_english_keeps_up(page, source):
    """英文那份和中文互相链接，节数、表格行数、代码段数一样；除了语言链接，正文里没有漏下的中文。"""
    en, zh = page.read_text("utf-8"), source.read_text("utf-8")
    assert f"]({os.path.relpath(source, page.parent)})" in en and f"]({os.path.relpath(page, source.parent)})" in zh
    shape = lambda p: (len(re.findall(r"^#+ ", prose(p), re.M)), len(re.findall(r"^\|", prose(p), re.M)), [m[2] for m in FENCE.finditer(p.read_text("utf-8"))])
    assert shape(page) == shape(source)
    left = re.sub(r"\]\([^)]*\)", "]", en).replace("[简体中文]", "").replace("(屋檐)", "").replace(PIECE, "")
    left = left.replace('comment="不进备份"', "")  # 备份插件照这几个字认，不能翻译
    assert re.findall(r".*[一-鿿].*", left) == []


def test_protocol_is_whole():
    """拆成几篇以后，每一节只在一处，节号连着，总入口指得到每一篇，每一段都标着状态。"""
    index, parts = ROOT / "PROTOCOL.md", sorted((ROOT / "protocol").glob("*.md"))
    numbers = [int(n) for p in (index, *parts) for n in re.findall(r"^## (\d+)\. ", prose(p), re.M)]
    assert sorted(numbers) == list(range(1, 17))
    assert [p.name for p in parts if f"](protocol/{p.name})" not in prose(index)] == []
    bare = [h for p in parts for h in re.findall(r"^### (.+)$", prose(p), re.M) if not re.search(r"（(已定|试用|草稿)）$", h)]
    assert bare == []


def named(section: str) -> set[str]:
    """速查里这一节的表格写了哪些名字，去掉括号和参数。"""
    cells = check.rows(check.sections((ROOT / "docs/api.md").read_text("utf-8"))[section])
    return {re.match(r"\w+", c)[0] for c in cells}


def public_names(cls) -> set[str]:
    return {n for n in {*vars(cls), *inspect.get_annotations(cls)} if not n.startswith("_")}


def test_every_public_name_is_listed():
    from notes import kit

    assert named("Plugin") == public_names(Plugin)
    assert named("Host") == public_names(Host)
    assert named("Kit") == public_names(Kit) | {n for n in vars(kit) if not n.startswith("_")}
    assert named("声明用的小东西") == set(eavekit.__all__) - {"Plugin", "Host", "Kit"}
    assert named("check") <= set(vars(check)) and named("icon") <= set(vars(icon))
    assert named("前端 eavekit-web") == set(re.findall(r"^export (?:function|const) (\w+)", (ROOT / "web/index.js").read_text("utf-8"), re.M))


def test_arguments_are_right():
    """速查里写的参数，和代码一个不差。"""
    text = (ROOT / "docs/api.md").read_text("utf-8")
    for cls in (eavekit.Permission, eavekit.Setting, eavekit.Task, eavekit.Migration, eavekit.Person):
        told = re.search(rf"`{cls.__name__}\((.*?)\)`", text)[1]
        assert re.findall(r"(\w+)(?:=[^,]+)?(?:, |$)", told) == [f.name for f in dataclasses.fields(cls)]
    for title_, cls in (("Host", Host), ("Kit", Kit), ("Plugin", Plugin)):
        for cell in check.rows(check.sections(text)[title_]):
            if m := re.fullmatch(r"(\w+)\((.*)\)", cell):
                real = [p for p in inspect.signature(getattr(cls, m[1])).parameters if p not in ("self", "kw")]
                assert re.findall(r"\*?(\w+)(?:=[^,]+)?(?:, |$)", m[2]) == real, cell


def errors():
    """每一种 KitError 里固定不变的字，变化的地方断开。"""
    words = i18n.load("eavekit")[i18n.SOURCE]

    def fixed(text):
        return [p if isinstance(p, str) else None for p in i18n.parse(text)]

    yield from (("i18n.py", key, fixed(text)) for key, text in words.items() if key.startswith("kit.locales."))
    for file in sorted((ROOT / "eavekit").glob("*.py")):
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "KitError" and node.args:
                said = node.args[0].left if isinstance(node.args[0], ast.BinOp) else node.args[0]
                if isinstance(said, ast.Call):
                    if getattr(said.func, "id", "") == "T":
                        yield file.name, node.lineno, fixed(words[said.args[0].value])
                    else:
                        assert file.name == "i18n.py", f"{file.name}:{node.lineno} 看不出写了什么"
                    continue
                parts = said.values if isinstance(said, ast.JoinedStr) else [said]
                yield file.name, node.lineno, [p.value if isinstance(p, ast.Constant) else None for p in parts]


def test_every_error_is_explained():
    """对照表里的「…」能是任何字，写到一半也算，只要认得出是哪一条。"""
    told = [re.compile(".+".join(map(re.escape, c.split("…")))) for c in check.rows((ROOT / "docs/troubleshooting.md").read_text("utf-8")) if c.strip("…")]
    lost = []
    for file, line, parts in errors():
        said = "".join("某某" if p is None else p for p in [*parts, None])
        if not any(t.match(said) for t in told):
            lost.append(f"{file}:{line} {said}")
    assert lost == []
