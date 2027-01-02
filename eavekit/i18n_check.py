"""检查插件的多语言文字，见协议第 13 节。只管有 locales 文件夹的插件，由 eavekit.check 调用，只读文件。

查四样：两种语言的键一样多、参数一样；代码里用的键都有、没用的键删掉；安装包里带上了文件；没有漏下直接写着的中文。
不该翻译的中文，在那一行末尾写明原因：# i18n: 存进数据库的值。前端写 // i18n: 原因。"""

import ast
import json
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import i18n

WANTED = (i18n.SOURCE, "en")  # 官方插件都要有的。别的语言可以缺几条，不能多
LANGUAGE = re.compile(r"[a-z]{2,3}(-[A-Z][a-z]{3})?(-([A-Z]{2}|\d{3}))?")
KEY = re.compile(r"[a-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)*")
CJK = re.compile(r"[\u3400-\u9fff]")
SKIP = re.compile(r"(?:#|//) *i18n: *\S")
# 引号里的排在注释前面，网址里的 // 才不会当成注释
JS = re.compile(r"""(?P<s>'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`)|(?P<c>//[^\n]*|/\*.*?\*/)""", re.S)
JS_USE = re.compile(r"(?<![\w.$])t\(\s*(?:'([^'\n]*)'|\"([^\"\n]*)\"|`([^`$]*)(\$\{)?|(?=[^'\"`\s)]))")
NOT_SHOWN = {"KitError", "public"}  # 写给开发者看的，写中文也行
DECLARED = {"title", "about", "tags"}  # 插件类里的要直接写出来，打包工具读源码；翻译写在 plugin.title、plugin.about


class Used:
    """代码里用到的键。starts 是拼出来的键开头那一段，例如 T(f"kind.{x}")。"""

    def __init__(self) -> None:
        self.keys: set[str] = set()
        self.starts: set[str] = set()


def _catalogs(folder: Path, out: list[str]) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for file in sorted(folder.glob("*.json")):
        where = f"{folder.parent.name}/locales/{file.name}"
        twice: list[str] = []

        def pairs(got: list[tuple[str, Any]], twice: list[str] = twice) -> dict[str, Any]:
            twice += sorted({k for k, _ in got if [x for x, _ in got].count(k) > 1})
            return dict(got)

        try:
            words = json.loads(file.read_text("utf-8"), object_pairs_hook=pairs)
        except ValueError as e:
            out.append(f"{where} 不是 JSON：{e}")
            continue
        if not LANGUAGE.fullmatch(file.stem):
            out.append(f"{where} 的文件名要写成 zh-CN、en 这样的语言代码")
        if not isinstance(words, dict) or not all(isinstance(x, str) for x in words.values()):
            out.append(f"{where} 只能是一层键和文字")
            continue
        out += [f"{where} 里 {k} 写了两次" for k in twice]
        out += [f"{where} 的键 {k} 要用英文，例如 item.full" for k in words if not KEY.fullmatch(k)]
        found[file.stem] = words
    return found


def _compare(folder: Path, found: dict[str, dict[str, str]], out: list[str]) -> None:
    where = f"{folder.parent.name}/locales"
    out += [f"缺 {where}/{lang}.json" for lang in WANTED if not (folder / f"{lang}.json").is_file()]
    source, args = found.get(i18n.SOURCE, {}), dict[tuple[str, str], set[str]]()
    for lang, words in found.items():
        for key, text in words.items():
            try:
                args[lang, key] = i18n.names(text)
            except ValueError as e:
                out.append(f"{where}/{lang}.json 的 {key} 格式不对：{e}")
            if not text.strip():
                out.append(f"{where}/{lang}.json 的 {key} 是空的")
            if lang == "en" and CJK.search(text):
                out.append(f"{where}/en.json 的 {key} 里还有中文")
    for lang, words in found.items():
        if lang == i18n.SOURCE or not source:
            continue
        if lang in WANTED:
            out += [f"{where}/{lang}.json 缺 {k}" for k in source if k not in words]
        out += [f"{where}/{lang}.json 多了 {k}" for k in words if k not in source]
        for key in words:
            a, b = args.get((i18n.SOURCE, key)), args.get((lang, key))
            if a is not None and b is not None and a != b:
                out.append(f"{where}/{lang}.json 的 {key} 参数和中文不一样：{'、'.join(sorted(a ^ b))}")


def _called(node: ast.Call) -> str:
    return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")


def _keys(node: ast.expr, used: Used) -> list[str] | None:
    """T 的第一个参数写了哪些键。拼出来的记下开头，看不出来的是空。"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        a, b = _keys(node.body, used), _keys(node.orelse, used)
        return None if a is None or b is None else a + b
    if isinstance(node, ast.JoinedStr) and isinstance(node.values[0], ast.Constant) and "." in str(node.values[0].value):
        used.starts.add(str(node.values[0].value))
        return []
    return None


def _python(file: Path, name: str, words: dict[str, str], used: Used, out: list[str]) -> None:
    code = file.read_text("utf-8")
    lines = code.splitlines()

    def visit(node: ast.AST, in_plugin: bool = False) -> None:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return  # 说明文字
        if isinstance(node, ast.ClassDef):
            in_plugin = any("Plugin" in ast.unparse(b) for b in node.bases)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            in_plugin = False
        if in_plugin and isinstance(node, ast.Assign) and {n.id for t in node.targets for n in ast.walk(t) if isinstance(n, ast.Name)} & DECLARED:
            return
        if isinstance(node, ast.Call):
            called = _called(node)
            if called in NOT_SHOWN or isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id in ("log", "logger"):
                for x in ast.walk(node):  # 里面的 T 照样核对
                    if isinstance(x, ast.Call) and _called(x) == "T":
                        visit(x)
                return
            if called == "T" and node.args:
                keys = _keys(node.args[0], used)
                if keys is None:
                    out.append(f"{name}:{node.lineno} T 的键要直接写出来，或者写成 T(f\"kind.{{x}}\") 这样")
                used.keys.update(keys or ())
                given = {k.arg for k in node.keywords}
                for key in keys or ():
                    if key in words and None not in given and (odd := given ^ _names(words[key])):
                        out.append(f"{name}:{node.lineno} {key} 的参数对不上：{'、'.join(sorted(map(str, odd)))}")
                for x in (*node.args[1:], *node.keywords):
                    visit(x)
                return
            if called == "Task":  # 第一个是存进库的名字
                for x in (*node.args[1:], *(k for k in node.keywords if k.arg != "name")):
                    visit(x)
                return
        if isinstance(node, ast.Constant | ast.JoinedStr):
            said = node.value if isinstance(node, ast.Constant) else "".join(str(x.value) for x in node.values if isinstance(x, ast.Constant))
            if isinstance(said, str) and CJK.search(said) and not any(SKIP.search(x) for x in lines[node.lineno - 1:node.end_lineno]):
                out.append(f"{name}:{node.lineno} 还有直接写着的中文：{said.strip()[:20]}")
            if isinstance(node, ast.JoinedStr):
                for x in node.values:
                    if isinstance(x, ast.FormattedValue):
                        visit(x.value)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, in_plugin)

    visit(ast.parse(code))


def _names(text: str) -> set[str]:
    try:
        return i18n.names(text)
    except ValueError:
        return set()


def _script(file: Path, name: str, used: Used, out: list[str]) -> None:
    code = file.read_text("utf-8")
    lines = code.splitlines()
    bare = JS.sub(lambda m: m[0] if m["s"] else re.sub(r"[^\n]", " ", m[0]), code)  # 去掉注释，行号不变
    for m in JS_USE.finditer(bare):
        line = code.count("\n", 0, m.start()) + 1
        if m[4]:
            used.starts.add(m[3])
        elif (key := next((x for x in m.groups()[:3] if x is not None), None)) is not None:
            used.keys.add(key)
            if m[1] is not None and (other := re.match(r"\s*:\s*'([^'\n]*)'", bare[m.end():])):
                used.keys.add(other[1])
        elif both := re.match(r"[^'\"`\n]*?\?\s*'([^'\n]*)'\s*:\s*'([^'\n]*)'", bare[m.end():]):  # t(x ? 'a' : 'b')
            used.keys.update(both.groups())
        elif not SKIP.search(lines[line - 1]):
            out.append(f"{name}:{line} t 的键要直接写出来，或者写成 t(`kind.${{x}}`) 这样")
    for at, text in enumerate(bare.splitlines()):
        if CJK.search(text) and not SKIP.search(lines[at]):
            out.append(f"{name}:{at + 1} 还有直接写着的中文：{text.strip()[:40]}")


def _match(where: str, source: dict[str, str], used: Used, out: list[str]) -> None:
    out += [f"{where}/locales/{i18n.SOURCE}.json 缺 {k}，代码里用到了" for k in sorted(used.keys - source.keys())]
    out += [f"{where}/locales/{i18n.SOURCE}.json 里没有 {x} 开头的" for x in sorted(used.starts) if not any(k.startswith(x) for k in source)]
    out += [f"{where}/locales/{i18n.SOURCE}.json 的 {k} 没有用到，删掉它" for k in source
            if k not in used.keys and k.split(".")[0] != "plugin" and not any(k.startswith(x) for x in used.starts)]


def _packed(root: Path, here: Path) -> Iterator[str]:
    """忘了写进打包配置的，装上才发现没有文字。"""
    if (file := root / "pyproject.toml").is_file():
        told = tomllib.loads(file.read_text("utf-8")).get("tool", {}).get("setuptools", {}).get("package-data", {})
        if not any(x.startswith(("locales/", "**")) for some in told.values() for x in some):
            yield f'pyproject.toml 的 package-data 里没写 locales，加上 {here.name} = ["locales/*.json"]'
    if (root / "web/locales").is_dir() and (file := root / "web/package.json").is_file() and "locales" not in json.loads(file.read_text("utf-8")).get("files", []):
        yield "web/package.json 的 files 里没写 locales"


def problems(plugin: Any, here: Path) -> list[str]:
    """here 是插件的包。没有 locales 的插件不查，旧插件不用改。"""
    out: list[str] = []
    if not here.is_dir() or not (here / "locales").is_dir():
        return out
    found, used = _catalogs(here / "locales", out), Used()
    _compare(here / "locales", found, out)
    source = found.get(i18n.SOURCE, {})
    for file in sorted(here.rglob("*.py")):
        _python(file, str(file.relative_to(here)), source, used, out)
    _match(here.name, source, used, out)
    for key, said in (("plugin.title", plugin.title), ("plugin.about", plugin.about)):
        if said and source.get(key) != said:
            out.append(f"{here.name}/locales/{i18n.SOURCE}.json 的 {key} 要和插件类里写的一样：{said}")
    root = here.parent
    if (root / "pyproject.toml").is_file():  # 在它自己的仓库里才看得到前端和打包配置
        out += _packed(root, here)
        if (web := root / "web").is_dir() and (web / "locales").is_dir():
            found, used = _catalogs(web / "locales", out), Used()
            _compare(web / "locales", found, out)
            for file in sorted(web.rglob("*.js")):
                if "node_modules" not in file.parts and not file.name.endswith(".test.js"):
                    _script(file, f"web/{file.relative_to(web)}", used, out)
            _match("web", found.get(i18n.SOURCE, {}), used, out)
        elif web.is_dir():
            out.append("后端有 locales，web 里也要有 web/locales")
    return out
