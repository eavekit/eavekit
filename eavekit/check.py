"""检查插件好不好维护，见协议第 13 节。只读代码和说明，不连数据库，不改文件。

命令行：python -m eavekit.check 模块:kit [--api 接口清单.json] [--save]
    例如在 examples 里：python -m eavekit.check notes:kit
    --api 和以前存的接口清单比，少了就报错；加 --save 把现在的存进去
测试里：from eavekit import check，assert check.problems(kit) == []
"""
import argparse
import ast
import importlib
import json
import re
import sys
from contextlib import contextmanager
from importlib import metadata
from pathlib import Path

from . import i18n_check, icon, merge
from .written import bad_tags

HEADINGS = ["做什么", "安装和开关", "依赖", "设置", "权限", "接口", "数据表", "停用和移除", "升级记录"]
CODE = re.compile(r"`([^`]+)`")


def home(plugin) -> tuple[Path, str]:
    """插件的代码在哪：一个文件夹，或者单独一个文件。"""
    name = type(plugin).__module__
    file = Path(sys.modules[name].__file__)
    return (file.parent, name) if file.name == "__init__.py" else (file, name)


def readme(plugin) -> Path:
    """说明在哪：仓库最外层，和 pyproject.toml 放一起。只有一个文件的插件，在它旁边，同名。"""
    here, _ = home(plugin)
    return here.parent / "README.md" if here.is_dir() else here.with_suffix(".md")


def written(plugin) -> str | None:
    """说明的内容，没有就是空。从安装包装的插件旁边没有这个文件，内容在安装包的元数据里。"""
    here, name = home(plugin)
    if (file := readme(plugin)).is_file() and (here.is_file() or (file.parent / "pyproject.toml").is_file()):  # 旁边没有 pyproject.toml 的，不是它的仓库
        return file.read_text("utf-8")
    for dist in metadata.packages_distributions().get(name.partition(".")[0], []) if here.is_dir() else []:
        if text := metadata.metadata(dist).json.get("description"):
            return str(text)
    return None


def changelog(plugin) -> str | None:
    """仓库里和说明放在一起的 CHANGELOG.md，没有就是空。它不进安装包，从安装包装的插件也是空。"""
    here, _ = home(plugin)
    file = here.parent / "CHANGELOG.md"
    return file.read_text("utf-8") if here.is_dir() and file.is_file() and (here.parent / "pyproject.toml").is_file() else None


def unrecorded(version: str, told: str, log: str | None, installed: bool) -> str:
    """更新日志里有没有这一版，返回哪里不对，空的就是有。told 是说明的「升级记录」，log 是 CHANGELOG.md。"""
    if log is not None:
        return "" if re.search(rf"^## +{re.escape(version)}(?![\w.])", log, re.M) else f"CHANGELOG.md 里没有 {version} 这一版"
    if re.search(rf"^### +{re.escape(version)}\b", told, re.M) or installed and "CHANGELOG.md" in told:  # 安装包里没有更新日志，只有链接
        return ""
    return f"升级记录里没有 {version} 这一版"


def sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## +(.+?) *$", text, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def rows(text: str) -> set[str]:
    """表格每一行第一格里用反引号括起来的字。"""
    first = [line.split("|")[1] for line in text.splitlines() if line.startswith("|") and line.count("|") > 2]
    return {m for cell in first for m in CODE.findall(cell)}


def imports(here: Path, name: str):
    """这个插件引用了哪些模块，返回 (文件, 模块的全名)。"""
    for file in here.rglob("*.py") if here.is_dir() else [here]:
        inside = [name, *file.relative_to(here).with_suffix("").parts] if here.is_dir() else name.split(".")
        package = ".".join(inside).split(".")[:-1]
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                yield from ((file, a.name) for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = package[:len(package) - node.level + 1] if node.level else []
                module = ".".join([*base, *([node.module] if node.module else [])])
                yield from ((file, f"{module}.{a.name}") for a in node.names)


def sends(here: Path):
    """代码里直接写着名字发的事件，返回 (文件, 怎么发的, 事件)。名字是变量的看不出来。"""
    for file in here.rglob("*.py") if here.is_dir() else [here]:
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("emit", "after"):
                how = node.func.attr
                name = node.args[how == "after"] if len(node.args) > (how == "after") else None
                if isinstance(name, ast.Constant) and isinstance(name.value, str) and re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z0-9_.]+", name.value):
                    yield file, how, name.value


def routes(plugin) -> set[str]:
    return {f"{m} {r.path}" for router in plugin.routers() for r in merge.flat(router) for m in (getattr(r, "methods", None) or ["WEBSOCKET"])}


def problems(kit, api: dict[str, list[str]] | None = None) -> list[str]:
    """有哪些不合要求的，空的就是都过了。"""
    out = []
    homes = {p.name: home(p)[1] for p in kit.plugins}
    for p in kit.plugins:
        def say(text, p=p):
            out.append(f"{p.name}：{text}")

        here, name = home(p)
        for file, module in imports(here, name):
            for other, theirs in homes.items():
                if theirs != name and f"{module}.".startswith(f"{theirs}.") and not f"{module}.".startswith(f"{theirs}.api."):
                    say(f"{file.name} 引用了插件 {other} 的内部代码 {module}")
            top, *rest = module.split(".")  # 插件自己的测试里只装了自己，别的插件只能从包名认
            if top.startswith("eavekit_") and top != name.split(".")[0] and top not in homes.values() and rest[:1] != ["api"]:
                say(f"{file.name} 引用了别的插件的内部代码 {module}")

        how_sent: dict[str, str] = {}
        for file, how, event in sends(here):
            if how_sent.setdefault(event, how) != how:
                say(f"{file.name} 里 {event} 用 kit.emit 和 kit.after 都发，一个事件只用一种")
            if event.split(".")[0] in homes.keys() - {p.name}:
                say(f"{file.name} 替别的插件发 {event}，只能发自己名下的")
            right, wrong = ("on", "after") if how == "emit" else ("after", "on")
            for other in kit.plugins:
                if event in getattr(other, wrong) and event not in getattr(other, right):
                    say(f"{event} 是用 kit.{how} 发的，插件 {other.name} 写在 {wrong} 里，收不到，要写在 {right} 里")

        mine, doc = routes(p), written(p)
        here_paths = {x.split(" ", 1)[1] for x in mine}
        for path in sorted({*p.polls, *(x for _, x in p.large_bodies)} - here_paths):
            say(f"polls 或 large_bodies 里的 {path} 不是它的接口")
        tables = dict(p.metadata.tables) if p.metadata is not None else {}
        for gone in sorted(set((api or {}).get(p.name, [])) - mine):
            say(f"少了接口 {gone}")
        for table in tables.values():
            for key in table.foreign_keys:
                if key.target_fullname.rsplit(".", 1)[0] not in tables:
                    say(f"表 {table.name} 对别人的表建了外键 {key.target_fullname}")
        if why := bad_tags(p.tags):
            say(why)
        for why in i18n_check.problems(p, here):
            say(why)
        if doc is None:
            say(f"没有说明 {readme(p).name}")
            continue
        parts = sections(doc)
        if [h for h in parts if h in HEADINGS] != HEADINGS:
            say("说明的标题不全或次序不对，要有：" + "、".join(HEADINGS))
            continue
        for title, want in {"设置": {s.key for s in p.settings}, "权限": {x.key for x in p.permissions}, "接口": mine, "数据表": set(tables)}.items():
            told = rows(parts[title])
            for key in sorted(want - told):
                say(f"说明的「{title}」里没写 {key}")
            for key in sorted(told - want):
                say(f"说明的「{title}」里有 {key}，代码里没有")
        for table in tables:
            row = next((x for x in parts["数据表"].splitlines() if f"`{table}`" in x), "")
            if not table.startswith(p.name) and "沿用" not in row:
                say(f"表 {table} 不以插件名开头，沿用老表要在说明里写「沿用」")
        if (picture := here / "icon.svg").is_file():
            for why in icon.look(picture.read_text("utf-8"))[1]:
                say(f"图标{why}")
        version = getattr(p, "version", "")
        installed = here.is_dir() and not (here.parent / "pyproject.toml").is_file()
        if version and (why := unrecorded(version, parts["升级记录"], changelog(p), installed)):
            say(why)
    return out


@contextmanager
def no_commit(db):
    """测试里包住别人会调用的函数：自己提交或回滚就报错。"""
    def refuse(*_):
        raise AssertionError("被别的插件调用的函数不能自己提交或回滚，由调用的一方来")

    db.commit = db.rollback = refuse
    try:
        yield db
    finally:
        del db.commit, db.rollback


def main() -> int:
    parser = argparse.ArgumentParser(description="检查插件好不好维护")
    parser.add_argument("kit", help="模块:变量，例如 notes:kit")
    parser.add_argument("--api", type=Path, help="接口清单存在哪")
    parser.add_argument("--save", action="store_true", help="把现在的接口存进清单")
    args = parser.parse_args()
    sys.path.insert(0, "")
    module, _, name = args.kit.partition(":")
    kit = getattr(importlib.import_module(module), name or "kit")
    old = json.loads(args.api.read_text("utf-8")) if args.api and args.api.is_file() else None
    found = problems(kit, old)
    print("\n".join(found) or f"{len(kit.plugins)} 个插件都过了")
    if args.save and args.api:
        args.api.write_text(json.dumps({p.name: sorted(routes(p)) for p in kit.plugins}, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return bool(found)


if __name__ == "__main__":
    sys.exit(main())
