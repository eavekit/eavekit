"""站点的一份配置文件：装哪些插件、哪一版、设置和密钥从哪来。写法见 docs/site-file.md。

    here = site.read("site.toml")
    kit = Kit(Site(here), here.plugins())

命令行：python -m eavekit.site site.toml          核对装着的和写的对不对得上
        python -m eavekit.site site.toml --pip    列出要装的，带哈希，交给 pip --require-hashes
        python -m eavekit.site site.toml --get vendor    把要装的前后端安装包下载到 vendor/，核对哈希
        python -m eavekit.site site.toml --web web/package.json    核对前端装的是不是同一版
        python -m eavekit.site site.toml --new-key 名字    给 [secrets] 里写成 file: 的那个生成一个随机密钥
"""

import base64
import hashlib
import importlib
import json
import os
import re
import secrets
import subprocess
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

from . import i18n, settings, wants, written
from .errors import KitError, Refuse
from .plugin import Plugin

T = i18n.of("eavekit")
GROUP = "eavekit.plugins"
KEYS = {"version", "sha256", "web", "path", "on", "fixed", "skip", "force", "settings", "args"}
OFFICIAL = Path(__file__).with_name("official.toml")


@dataclass(frozen=True)
class Wanted:
    """配置里写的一个插件。version 和 path 二选一：装好的包，或者站点自己仓库里的文件夹。"""

    name: str
    version: str = ""
    sha256: str = ""
    web: str = ""  # 前端安装包的哈希
    path: str = ""
    on: bool = True
    fixed: bool = False  # 关了后台就进不来的，插件管理里不让关
    skip: bool = False  # 它自己说坏了不能跳过，这个站点允许跳过
    force: str = ""  # 版本对不上也加载："插件版本@框架版本"，两个版本变了就作废
    settings: Mapping[str, Any] = field(default_factory=dict)
    args: Mapping[str, Any] = field(default_factory=dict)

    @property
    def package(self) -> str:
        return f"eavekit-{self.name.replace('_', '-')}"

    @property
    def files(self) -> dict[str, str]:
        """发版的两个文件名和它们的哈希。"""
        out = {f"eavekit_{self.name}-{self.version}+eave-py3-none-any.whl": self.sha256}
        return {**out, f"{self.package}-web-{self.version}.tgz": self.web} if self.web else out

    @property
    def here(self) -> str:
        """环境里装着哪一版，没装是空的。"""
        try:
            return metadata.version(self.package).split("+")[0]
        except metadata.PackageNotFoundError:
            return ""


@dataclass(frozen=True)
class SiteFile:
    folder: Path
    wanted: tuple[Wanted, ...]
    secrets: Mapping[str, str] = field(repr=False)
    replace: Mapping[str, str] = field(default_factory=dict)  # 用别的插件顶替某个依赖，交给 Kit(..., replace=here.replace)

    def plugins(self, tolerate: bool = False) -> list[Plugin]:
        """按写的把插件建出来，on = false 的不建。装着的版本和写的不一样就报错。

        tolerate 和 Kit 的一起用：引用不了、建不出来的换成占位的，由 Kit 去跳过。文件本身写错的照样报错。"""
        if not tolerate and (wrong := self.problems()):
            raise KitError("配置文件和装着的对不上：" + "；".join(wrong))
        out = []
        for w in (w for w in self.wanted if w.on):
            args = {k: self.secret(v.removeprefix("secret:")) if isinstance(v, str) and v.startswith("secret:") else v for k, v in w.args.items()}
            try:
                if tolerate and (wrong := self._problem(w)):
                    raise KitError(T("kit.file.differs", name=w.name, why=wrong))
                plugin = self.kind(w)(**args)
            except Exception as e:  # noqa: BLE001
                if not tolerate:
                    raise
                out.append(self._absent(w, e))
                continue
            if plugin.name != w.name:
                raise KitError(f"配置里写的是 {w.name}，代码里叫 {plugin.name}")
            if lost := sorted(set(w.settings) - {s.key for s in plugin.settings}):
                raise KitError(f"插件 {w.name} 没有设置 {'、'.join(lost)}")
            for s in plugin.settings:
                if s.key in w.settings:
                    if s.secret and w.settings[s.key]:
                        raise KitError(f"配置文件里直接写着保密的设置 {s.key}，从文件里删掉，到后台的设置页里填")
                    try:
                        settings.clean(s, w.settings[s.key])
                    except Refuse as e:
                        raise KitError(f"配置文件里 {w.name} 的设置 {s.key} 不对：{e.detail}") from None
            out.append(plugin)
        return out

    def _absent(self, w: Wanted, cause: Exception) -> Plugin:
        try:
            told = written.of(self.where(w))
        except (KitError, metadata.PackageNotFoundError):
            told = {}
        # 连它写了什么都读不出来的，当成不能跳过：说不定它就是守门的
        return absent({"essential": not told, **told, "name": w.name, "version": told.get("version", w.version)}, cause)

    def kind(self, w: Wanted) -> type[Plugin]:
        """这个插件的类，要自己创建时用。关着的、没装在这台机器上的也能问，只要环境里有。"""
        module, _, kind = self.where(w).partition(":")
        if w.path and (home := str(self.folder / w.path)) not in sys.path:
            sys.path.insert(0, home)
        return getattr(importlib.import_module(module), kind)

    def kinds(self) -> dict[str, type[Plugin]]:
        """写着的每个插件的类，关着的也在内：{名字: 类}。例如每台机器开的不同，升级数据库时却要全部的。"""
        return {w.name: self.kind(w) for w in self.wanted}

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

    @property
    def fixed(self) -> set[str]:
        """不能在后台关掉的，交给 Manager(folder, fixed=here.fixed)。"""
        return {w.name for w in self.wanted if w.on and w.fixed}

    @property
    def kit(self) -> dict[str, Any]:
        """建 Kit 时要一起给的：Kit(Site(), here.plugins(), **here.kit)。"""
        on = [w for w in self.wanted if w.on]
        return {"replace": dict(self.replace), "skippable": [w.name for w in on if w.skip], "force": {w.name: w.force for w in on if w.force}}

    def spare(self) -> dict[str, str]:
        """装在环境里、现在关着的：{名字: 版本}。没有引用过它们的代码，也没建过表。"""
        return {w.name: w.version for w in self.wanted if not w.on and w.version and w.here == w.version}

    def new_key(self, name: str) -> Path:
        """生成 32 字节的随机钥匙，写进 [secrets] 里说的那个文件，只有自己能读。已经有了就不动。"""
        kind, _, where = self.secrets.get(name, "").partition(":")
        if kind != "file":
            raise KitError(f"密钥 {name} 要在 [secrets] 里写成 file:文件，才能替你生成")
        file = self.folder / where
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise KitError(f"{file} 已经有了，不覆盖。换掉它，原来加密的东西就解不开了") from None
        with os.fdopen(fd, "w") as f:
            f.write(base64.b64encode(secrets.token_bytes(32)).decode())
        return file

    def web_problems(self, file: Path) -> list[str]:
        """前端的 package.json 里，开着的插件是不是同一版。写版本号或安装包的文件名都认。"""
        told = json.loads(file.read_text("utf-8"))
        have = {**told.get("devDependencies", {}), **told.get("dependencies", {})}
        out = []
        for w in (w for w in self.wanted if w.on and w.web):
            got = have.get(f"{w.package}-web", "")
            if not re.search(rf"(?<![\d.]){re.escape(w.version)}(?![\d]|\.\d)", got):
                out.append(f"{w.package}-web 要 {w.version}，{file.name} 里{f'写的是 {got}' if got else '没有'}")
        return out

    def problems(self) -> list[str]:
        """要开的，写的和装着的哪里不一样，空的就是都对得上。"""
        return [x for w in self.wanted if w.on and (x := self._problem(w))]

    def _problem(self, w: Wanted) -> str:
        if w.path:
            return "" if (self.folder / w.path / "pyproject.toml").is_file() else T("kit.file.folder", name=w.name, path=w.path)
        if w.here == w.version:
            return ""
        return T("kit.file.other", name=w.name, want=w.version, have=w.here) if w.here else T("kit.file.none", name=w.name, want=w.version)

    def requirements(self) -> str:
        """给 pip --require-hashes 用的清单，只有写了版本的插件。别的依赖由站点自己的锁文件管。"""
        if bare := [w.name for w in self.wanted if w.version and not w.sha256]:
            raise KitError(f"{'、'.join(bare)} 没写 sha256，Releases 的 SHA256SUMS 里有")
        return "".join(f"{w.package}=={w.version}+eave --hash=sha256:{w.sha256}\n" for w in self.wanted if w.version)

    def get(self, folder: Path) -> list[str]:
        """用 gh 把要装的都下载到 folder，核对哈希。已经有而且对的不再下载。返回新下载的文件名。"""
        self.requirements()  # 先看哈希写全了没有
        folder.mkdir(parents=True, exist_ok=True)
        out = []
        for w in (w for w in self.wanted if w.version):
            for name, sha in w.files.items():
                file = folder / name
                if file.is_file() and _sha256(file) == sha:
                    continue
                run = ["gh", "release", "download", f"v{w.version}", "-R", f"eavekit/eavekit-plugin-{w.name.replace('_', '-')}", "-p", name, "-D", str(folder), "--clobber"]
                if not any(subprocess.run(run, stderr=subprocess.DEVNULL if n < 3 else None).returncode == 0 for n in range(4)):  # 网络不稳时多试几次
                    raise KitError(f"没能下载 {name}")
                if _sha256(file) != sha:
                    file.unlink()
                    raise KitError(f"下载的 {name} 和写的哈希对不上，已经删掉")
                out.append(name)
        return out

    def where(self, w: Wanted) -> str:
        """插件类在哪，从入口点找，写成「模块:类」。"""
        if w.path:
            told = tomllib.loads((self.folder / w.path / "pyproject.toml").read_text("utf-8"))
            points = told.get("project", {}).get("entry-points", {}).get(GROUP, {})
        else:
            points = {p.name: p.value for p in metadata.distribution(w.package).entry_points if p.group == GROUP}
        if w.name not in points:
            raise KitError(f'插件 {w.name} 没说自己的类在哪，它的 pyproject.toml 要写 [project.entry-points."{GROUP}"]')
        return points[w.name]


def absent(told: Mapping[str, Any], cause: Exception) -> Plugin:
    """顶替一个引用不了的插件：名字、能力和依赖照它写的，一接上就报错，好让 Kit 说清是谁、连带了谁。told 见 written.py。"""
    def setup(self: Plugin, kit: Any) -> None:
        raise cause if isinstance(cause, KitError) else KitError(T("kit.failed.import", name=self.name, error=type(cause).__name__)) from cause

    keep = {k: tuple(v) if isinstance(v, list) else v for k, v in told.items() if k in written.NAMES}
    # 没写协议的照样补上，不然只会说没写协议，盖住真的原因
    return type("Absent", (Plugin,), {**keep, "protocol": told.get("protocol") or "0.1", "setup": setup})()


def _sha256(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def official() -> dict[str, dict[str, Any]]:
    """这一版框架带的官方名单，写法和站点的配置文件一样。"""
    return tomllib.loads(OFFICIAL.read_text("utf-8"))["plugins"]


def read(file: str | Path) -> SiteFile:
    """读配置文件。写错的键、像密钥的值，读的时候就报错。

    写了 official = true 的，先放进官方名单，再用文件里写的盖上去。"""
    file = Path(file)
    told = tomllib.loads(file.read_text("utf-8"))
    if odd := sorted(set(told) - {"official", "plugins", "replace", "secrets"}):
        raise KitError(f"配置文件中有无法识别的 {'、'.join(odd)}")
    base, mine = official() if told.get("official") else {}, told.get("plugins", {})
    wanted = []
    for name in (*base, *(n for n in mine if n not in base)):
        x = mine.get(name, base.get(name))
        if odd := sorted(set(x) - KEYS):
            raise KitError(f"插件 {name} 有无法识别的 {'、'.join(odd)}")
        if name in base and name in mine and not x.get("version") and not x.get("path"):  # 没另写版本的，用名单里的
            x = {**{k: base[name][k] for k in ("version", "sha256", "web", "fixed", "args") if k in base[name]}, **x}
        w = Wanted(name, **x)
        if bool(w.version) == bool(w.path):
            raise KitError(f"插件 {name} 要写 version 或 path，写一个")
        if any(x and not re.fullmatch(r"[0-9a-f]{64}", x) for x in (w.sha256, w.web)):
            raise KitError(f"插件 {name} 的 sha256 或 web 格式错误")
        if w.force and not re.fullmatch(r"\d+\.\d+\.\d+@\d+\.\d+\.\d+", w.force):
            raise KitError(f"插件 {name} 的 force 要写成「插件版本@框架版本」，例如 0.2.1@0.1.10")
        wanted.append(w)
    keys = told.get("secrets", {})
    if bare := sorted(k for k, v in keys.items() if not re.fullmatch(r"env:[A-Za-z_][A-Za-z0-9_]*|file:.+", str(v))):
        raise KitError(f"密钥 {'、'.join(bare)} 不要直接写在文件里，写 env:环境变量名 或 file:文件")
    replace = told.get("replace", {})
    if odd := sorted(k for k, v in replace.items() if not wants.PROJECT.fullmatch(k) or v != wants.SITE and not wants.PROJECT.fullmatch(str(v))):
        raise KitError(f"[replace] 里的 {'、'.join(odd)} 格式错误，两边都应为“组织/仓库”，右边也可以是 site")
    return SiteFile(file.parent, tuple(wanted), keys, replace)


def main() -> None:
    more = sys.argv[2:]
    if len(sys.argv) < 2 or more not in ([], ["--pip"]) and (len(more) != 2 or more[0] not in ("--get", "--web", "--new-key")):
        sys.exit("用法：python -m eavekit.site 配置文件 [--pip | --get 文件夹 | --web package.json | --new-key 名字]")
    try:
        here = read(sys.argv[1])
        if more == ["--pip"]:
            print(here.requirements(), end="")
        elif more[:1] == ["--new-key"]:
            print(f"密钥已写入 {here.new_key(more[1])}。请另外保存一份，放在这台服务器以外：丢失后，用它加密的内容将无法解密")
        elif more[:1] == ["--web"]:
            if wrong := here.web_problems(Path(more[1])):
                sys.exit("\n".join(wrong))
            print("前端都是同一版")
        elif more:
            print(f"新下载 {len(here.get(Path(more[1])))} 个，哈希都对")
        elif wrong := here.problems():
            sys.exit("\n".join(wrong))
        else:
            print(f"{sum(w.on for w in here.wanted)} 个插件都对得上")
    except (KitError, OSError, tomllib.TOMLDecodeError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
