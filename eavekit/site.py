"""站点的一份配置文件：装哪些插件、哪一版、设置和密钥从哪来。写法见 docs/site-file.md。

    here = site.read("site.toml")
    kit = Kit(Site(here), here.plugins())

命令行：python -m eavekit.site site.toml          核对装着的和写的对不对得上
        python -m eavekit.site site.toml --pip    列出要装的，带哈希，交给 pip --require-hashes
"""

import importlib
import os
import re
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

from . import settings
from .errors import KitError, Refuse
from .plugin import Plugin

GROUP = "eavekit.plugins"
KEYS = {"version", "sha256", "path", "on", "settings", "args"}


@dataclass(frozen=True)
class Wanted:
    """配置里写的一个插件。version 和 path 二选一：装好的包，或者站点自己仓库里的文件夹。"""

    name: str
    version: str = ""
    sha256: str = ""
    path: str = ""
    on: bool = True
    settings: Mapping[str, Any] = field(default_factory=dict)
    args: Mapping[str, Any] = field(default_factory=dict)

    @property
    def package(self) -> str:
        return f"eavekit-{self.name.replace('_', '-')}"


@dataclass(frozen=True)
class SiteFile:
    folder: Path
    wanted: tuple[Wanted, ...]
    secrets: Mapping[str, str] = field(repr=False)

    def plugins(self) -> list[Plugin]:
        """按写的把插件建出来，on = false 的不建。装着的版本和写的不一样就报错。"""
        if wrong := self.problems():
            raise KitError("配置文件和装着的对不上：" + "；".join(wrong))
        out = []
        for w in self.wanted:
            if w.on:
                module, _, kind = self._where(w).partition(":")
                if w.path and (home := str(self.folder / w.path)) not in sys.path:
                    sys.path.insert(0, home)
                plugin = getattr(importlib.import_module(module), kind)(**w.args)
                if plugin.name != w.name:
                    raise KitError(f"配置里写的是 {w.name}，代码里叫 {plugin.name}")
                if lost := sorted(set(w.settings) - {s.key for s in plugin.settings}):
                    raise KitError(f"插件 {w.name} 没有设置 {'、'.join(lost)}")
                for s in plugin.settings:
                    if s.key in w.settings:
                        try:
                            settings.clean(s, w.settings[s.key])
                        except Refuse as e:
                            raise KitError(f"配置文件里 {w.name} 的设置 {s.key} 不对：{e.detail}") from None
                out.append(plugin)
        return out

    @property
    def settings(self) -> dict[str, Any]:
        """写在文件里的设置。站点的 Host.setting 先看后台改过的，再看这里，都没有的给 default。"""
        return {k: v for w in self.wanted for k, v in w.settings.items()}

    def secret(self, name: str) -> str:
        """密钥的值，现读，不存。没写或读不到就报错，报错里只有名字。"""
        kind, _, where = self.secrets.get(name, "").partition(":")
        got = os.environ.get(where, "") if kind == "env" else ""
        if kind == "file":
            try:
                got = (self.folder / where).read_text("utf-8").strip()
            except OSError:
                pass
        if not got:
            raise KitError(f"没有密钥 {name}，看配置文件的 [secrets] 和它指的地方")
        return got

    def problems(self) -> list[str]:
        """写的和装着的哪里不一样，空的就是都对得上。"""
        out = []
        for w in self.wanted:
            if w.path:
                if not (self.folder / w.path / "pyproject.toml").is_file():
                    out.append(f"{w.name} 的文件夹 {w.path} 里没有 pyproject.toml")
                continue
            try:
                have = metadata.version(w.package).split("+")[0]
            except metadata.PackageNotFoundError:
                out.append(f"{w.name} 要 {w.version}，没有装")
                continue
            if have != w.version:
                out.append(f"{w.name} 要 {w.version}，装着的是 {have}")
        return out

    def requirements(self) -> str:
        """给 pip --require-hashes 用的清单，只有写了版本的插件。别的依赖由站点自己的锁文件管。"""
        if bare := [w.name for w in self.wanted if w.version and not w.sha256]:
            raise KitError(f"{'、'.join(bare)} 没写 sha256，Releases 的 SHA256SUMS 里有")
        return "".join(f"{w.package}=={w.version}+eave --hash=sha256:{w.sha256}\n" for w in self.wanted if w.version)

    def _where(self, w: Wanted) -> str:
        """插件类在哪，从入口点找，写成「模块:类」。"""
        if w.path:
            told = tomllib.loads((self.folder / w.path / "pyproject.toml").read_text("utf-8"))
            points = told.get("project", {}).get("entry-points", {}).get(GROUP, {})
        else:
            points = {p.name: p.value for p in metadata.distribution(w.package).entry_points if p.group == GROUP}
        if w.name not in points:
            raise KitError(f'插件 {w.name} 没说自己的类在哪，它的 pyproject.toml 要写 [project.entry-points."{GROUP}"]')
        return points[w.name]


def read(file: str | Path) -> SiteFile:
    """读配置文件。写错的键、像密钥的值，读的时候就报错。"""
    file = Path(file)
    told = tomllib.loads(file.read_text("utf-8"))
    if odd := sorted(set(told) - {"plugins", "secrets"}):
        raise KitError(f"配置文件里有不认识的 {'、'.join(odd)}")
    wanted = []
    for name, x in told.get("plugins", {}).items():
        if odd := sorted(set(x) - KEYS):
            raise KitError(f"插件 {name} 有不认识的 {'、'.join(odd)}")
        w = Wanted(name, **x)
        if bool(w.version) == bool(w.path):
            raise KitError(f"插件 {name} 要写 version 或 path，写一个")
        if w.sha256 and not re.fullmatch(r"[0-9a-f]{64}", w.sha256):
            raise KitError(f"插件 {name} 的 sha256 写得不对")
        wanted.append(w)
    secrets = told.get("secrets", {})
    if bare := sorted(k for k, v in secrets.items() if not re.fullmatch(r"env:[A-Za-z_][A-Za-z0-9_]*|file:.+", str(v))):
        raise KitError(f"密钥 {'、'.join(bare)} 不要直接写在文件里，写 env:环境变量名 或 file:文件")
    return SiteFile(file.parent, tuple(wanted), secrets)


def main() -> None:
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--pip"]):
        sys.exit("用法：python -m eavekit.site 配置文件 [--pip]")
    try:
        here = read(sys.argv[1])
        if sys.argv[2:]:
            print(here.requirements(), end="")
        elif wrong := here.problems():
            sys.exit("\n".join(wrong))
        else:
            print(f"{len(here.wanted)} 个插件都对得上")
    except (KitError, OSError, tomllib.TOMLDecodeError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
