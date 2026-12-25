"""插件写着的介绍。不运行代码，读出插件类里直接写着的 name、depends 这些：打包工具用它，引用就出错的插件也靠它认出是谁。"""

import ast
from collections.abc import Sequence
from functools import cache
from importlib import metadata, util
from pathlib import Path
from typing import Any

LISTS = ("depends", "suggests", "needs", "uses", "provides")
NAMES = {"name", "title", "about", "tags", "version", "protocol", "project", "essential", *LISTS}
MOST_TAGS, LONG_TAG = 5, 8  # 最多几个标签，一个最多几个字


def constants(code: str, kind: str) -> dict[str, Any]:
    """code 里 kind 这个类写着的。写错、找不到，或者是算出来的，抛 ValueError。"""
    try:
        nodes = ast.parse(code).body
    except SyntaxError as e:
        raise ValueError(f"代码有语法错误，在第 {e.lineno} 行") from e
    for node in nodes:
        if isinstance(node, ast.ClassDef) and node.name == kind:
            pairs: list[tuple[ast.expr, ast.expr]] = []
            for line in node.body:
                if isinstance(line, ast.AnnAssign) and line.value:
                    pairs.append((line.target, line.value))
                for target in line.targets if isinstance(line, ast.Assign) else ():
                    both = isinstance(target, ast.Tuple) and isinstance(line.value, ast.Tuple) and len(target.elts) == len(line.value.elts)
                    pairs += zip(target.elts, line.value.elts, strict=True) if both else [(target, line.value)]  # type: ignore[union-attr]
            out: dict[str, Any] = {}
            for t, v in pairs:
                if isinstance(t, ast.Name) and t.id in NAMES:
                    try:
                        out[t.id] = ast.literal_eval(v)
                    except ValueError:
                        raise ValueError(f"插件类的 {t.id} 要直接写出来，不能算出来") from None
            return out
    raise ValueError(f"没有找到类 {kind}，它要直接写在包的 __init__.py 里")


def _plain(code: str, kind: str) -> bool:
    """直接从 Plugin 来的，写着的就是全部。"""
    try:
        nodes = ast.parse(code).body
    except SyntaxError:
        return False
    for node in nodes:
        if isinstance(node, ast.ClassDef) and node.name == kind:
            return all((b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else "") == "Plugin" for b in node.bases)
    return False


def of(where: str) -> dict[str, Any]:
    """「模块:类」写着的。只找文件，不引用。读不出来，或者还从别的类继承、可能没写全的，是空的。"""
    module, _, kind = where.partition(":")
    try:
        spec = util.find_spec(module)
        code = Path(spec.origin).read_text("utf-8") if spec and spec.origin else ""
        return constants(code, kind) if _plain(code, kind) else {}
    except (ValueError, ImportError, OSError):
        return {}


def bad_tags(tags: Any) -> str:
    """标签哪里写得不对，空的就是对。"""
    if not isinstance(tags, tuple | list) or not all(isinstance(t, str) for t in tags):
        return '标签要写成 ("安全", "通知") 这样，只有一个时别漏了逗号'
    if len(tags) > MOST_TAGS or len(set(tags)) != len(tags):
        return f"标签最多 {MOST_TAGS} 个，不能重复"
    if (odd := next((t for t in tags if not 0 < len(t) <= LONG_TAG or not t.isprintable() or any(c.isspace() for c in t)), None)) is not None:
        return f"标签“{odd}”要写成 {LONG_TAG} 个字以内的一个词"
    return ""


@cache
def _summary(module: str) -> str:
    """这个模块所在安装包的 description。不是装上的没有。"""
    try:
        return next((str(metadata.metadata(d).get("Summary") or "") for d in metadata.packages_distributions().get(module, [])), "")
    except metadata.PackageNotFoundError:
        return ""


def about(plugin: Any) -> tuple[str, Sequence[str]]:
    """给人看的简介和标签。没写简介的用安装包的，标签写错的当没写，不为这点事让页面打不开。"""
    said, tags = getattr(plugin, "about", ""), getattr(plugin, "tags", ())
    module = type(plugin).__module__.partition(".")[0]
    return (said if isinstance(said, str) else "") or _summary(module), () if bad_tags(tags) else tuple(tags)
