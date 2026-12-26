"""插件依赖别的插件：写完整的项目名加版本范围，例如 "eavekit/eavekit-plugin-mail >=0.2,<0.3"。"""

import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass

from .errors import KitError
from .plugin import Plugin

PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+")
RULE = re.compile(r"(>=|<=|==|!=|<|>) *(\d+(?:\.\d+){0,2})")
SITE = "site"  # 替代里写它，表示这份能力由站点自己给，不用装


def number(version: str) -> tuple[int, int, int]:
    """1.2.3 → (1, 2, 3)，不够三段的补 0，后面的 rc1、+eave 不算。"""
    if not (m := re.match(r"\d+(\.\d+){0,2}", version)):
        raise ValueError(f"版本号要写成 0.2.1 这样，现在是 {version or '空的'}")
    got = [int(x) for x in m[0].split(".")]
    return tuple((got + [0, 0, 0])[:3])  # type: ignore[return-value]


@dataclass(frozen=True)
class Want:
    project: str
    rules: tuple[tuple[str, str], ...] = ()

    def allows(self, version: str) -> bool:
        have = number(version)
        compare = {">=": have.__ge__, "<=": have.__le__, "==": have.__eq__, "!=": have.__ne__, "<": have.__lt__, ">": have.__gt__}
        return all(compare[op](number(v)) for op, v in self.rules)

    def __str__(self) -> str:
        return f"{self.project} {','.join(op + v for op, v in self.rules)}".strip()


def parse(text: str) -> Want:
    """写错了抛 ValueError。"""
    project, _, rest = text.strip().partition(" ")
    parts = [x.strip() for x in rest.split(",")] if rest.strip() else []
    rules = [RULE.fullmatch(x) for x in parts]
    if not PROJECT.fullmatch(project) or not all(rules):
        raise ValueError(f"依赖要写成「组织/仓库 >=0.2,<0.3」这样，现在是 {text}")
    return Want(project, tuple((m[1], m[2]) for m in rules if m))


def of(p: Plugin, what: str) -> list[Want]:
    try:
        return [parse(x) for x in getattr(p, what)]
    except ValueError as e:
        raise KitError(f"插件 {p.name} 的 {what} 不对：{e}", p.name) from None


def lacking(p: Plugin, plugins: Iterable[Plugin], replace: Mapping[str, str]) -> list[str]:
    """它写在 suggests 里的，哪些没装、哪些版本不对，说给人看。顶替来的不核对版本。"""
    by, out = {x.project: x for x in plugins if x.project}, []
    for want in of(p, "suggests"):
        instead = replace.get(want.project, want.project)
        if instead == SITE:
            continue
        if instead not in by:
            out.append(f"{instead} 未安装")
        elif instead == want.project:
            try:
                fits = want.allows(by[instead].version)
            except ValueError:
                fits = False
            if not fits:
                out.append(f"需要 {want}，已安装的是 {by[instead].version or '没写版本的'}")
    return out


def check(plugins: Iterable[Plugin], replace: Mapping[str, str], forced: Collection[str] = (), waived: set[str] | None = None) -> dict[str, list[str]]:
    """核对装着的对不对得上，返回 {插件名: 它依赖的插件名}。forced 里的放过版本范围，真放过了就记进 waived。

    replace 是站点指定的替代：{项目名: 另一个项目名，或 "site"}。"""
    plugins = list(plugins)
    by: dict[str, Plugin] = {}
    for p in plugins:
        if p.project:
            if not PROJECT.fullmatch(p.project):
                raise KitError(f"插件 {p.name} 的 project 要写成「组织/仓库」，现在是 {p.project}", p.name)
            if (other := by.setdefault(p.project, p)) is not p:
                raise KitError(f"插件 {other.name} 和 {p.name} 写着同一个 project", clash=True)
    out: dict[str, list[str]] = {}
    for p in plugins:
        of(p, "suggests")
        out[p.name] = []
        for want in of(p, "depends"):
            instead = replace.get(want.project, want.project)
            if instead == SITE:
                continue
            if instead not in by:
                raise KitError(f"插件 {p.name} 依赖 {Want(instead, want.rules if instead == want.project else ())}，但没有装。装上它，或者在站点里写明用什么替代", p.name, instead)
            try:
                fits = instead != want.project or want.allows(by[instead].version)
            except ValueError as e:
                raise KitError(f"插件 {by[instead].name} 的 version 不对：{e}", by[instead].name) from None
            if not fits:
                if p.name not in forced:
                    raise KitError(f"插件 {p.name} 需要 {want}，已安装的是 {by[instead].version}", p.name)
                if waived is not None:
                    waived.add(p.name)
            out[p.name].append(by[instead].name)
    return out
