"""官方名单。发版前跑：

python tools/official.py                         公开的插件都换成官方更新源里最新的那版，重写 eavekit/official.toml。别的不变
python tools/official.py photos=0.2.1            同上，只是这个用写明的那版，可以写几个。不在更新源里的要换，也这样写
python tools/official.py --from releases.json    不从网上取更新源，用这个文件
python tools/official.py --try                   下载，装进临时的环境，默认开的和全部打开的各装配一遍
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent.parent
FILE = ROOT / "eavekit/official.toml"
SOURCE = "repos/eavekit/awesome-eavekit/contents/releases.json?ref=site"  # 更新源收过的版本和哈希
# 名字: (中文名, 一句话, 默认开不开, 是不是不能在后台关)
PLUGINS = {
    "safety": ("安全防护", "加密存放、限频、封禁、操作记录", True, True),
    "login": ("登录", "通行密钥、动态码，不用密码", True, True),
    "backup": ("备份", "加密备份、恢复演练、异地备份", True, False),
    "manager": ("插件管理", "在后台开关、安装、更新插件", True, True),
    "sso": ("单点登录", "别的程序用这里的账号登录", False, False),
    "mail": ("邮件", "往一个邮箱寄信，别的插件用它", False, False),
    "alerts": ("告警", "哪里不对，马上通知", False, False),
    "comments": ("评论", "网站上的评论，先审后发", False, False),
    "publish": ("发布", "把内容送到 GitHub 仓库", False, False),
    "writing": ("写作", "在后台写文章，配合发布用", False, False),
    "deploy": ("网站上线", "换上新做好的网站，能退回", False, False),
    "visits": ("访问统计", "每天多少人来，不记名", False, False),
    "search": ("检索", "一个框找遍全站，只给看得到的", False, False),
    "drive": ("网盘", "文件夹、历史版本、回收站、预览", False, False),
    "photos": ("照片识别", "网盘里的照片按人、事件、地点归好", False, False),
    "visitor": ("访客登录", "访客用邮箱或 GitHub 登录，和后台分开", False, False),
    "sponsor": ("赞助名单", "爱发电的新赞助排好队，点一下就上名单", False, False),
    "downloads": ("软件下载", "安装包放在自己网站上，自动取新版", False, False),
    "collect": ("收集", "软件的用户自愿交内容，收什么由站长定", False, False),
    "database": ("数据库", "看谁占得多，连接够不够，只读", False, False),
    "notes": ("便签", "记几条短便签", False, False),
    "transfer": ("快传", "同一个网里的设备传文件", False, False),
}
TRY = '''
import sys
from pathlib import Path
from eavekit import site, testing
from eavekit_manager import LiveKit as Kit

folder = Path(sys.argv[1])
for name in ("few", "all"):
    here = site.read(folder / f"{name}.toml")
    host = testing.Site(folder, {"people", "storage", "step_up"})
    host.stored |= here.settings
    kit = Kit(host, here.plugins())
    kit.prepare()
    kit.router()
    kit.start()
    kit.stop()
    assert kit.pending() == []
    print(name, [p.name for p in kit.plugins], "关着", sorted(here.spare()), "不能关", sorted(here.fixed))
    kit.host.engine().dispose()
'''


def ask(*what: str) -> bytes:
    """只用 REST：gh release 有时改走 GraphQL，云端用不了。"""
    for wait in (1, 3, 5, 0):  # 网络不稳时再试
        try:
            got = subprocess.run(["gh", "api", *what], capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            why = "超时"
        else:
            if got.returncode == 0:
                return got.stdout
            why = got.stderr.decode()
        time.sleep(wait)
    sys.exit(f"问不到 {what[0]}：{why}")


def assets(repo: str, tag: str) -> tuple[str, dict[str, int]]:
    """返回标签和每个文件的编号。标签空着就是最新发出来的那版。"""
    got = json.loads(ask(f"repos/eavekit/{repo}/releases/{f'tags/{tag}' if tag else 'latest'}").decode())
    return got["tag_name"], {a["name"]: a["id"] for a in got["assets"]}


def take(repo: str, number: int) -> bytes:
    return ask(f"repos/eavekit/{repo}/releases/assets/{number}", "-H", "Accept: application/octet-stream")


def release(name: str, version: str) -> tuple[str, dict[str, str]]:
    """返回版本和每个文件的哈希。"""
    repo = f"eavekit-plugin-{name}"
    tag, files = assets(repo, version and f"v{version}")
    return tag.removeprefix("v"), sums(take(repo, files["SHA256SUMS"]))


def sums(text: bytes) -> dict[str, str]:
    return {file.lstrip("*"): sha for sha, file in map(str.split, text.decode().splitlines())}


def shelf(file: Path | None) -> dict[str, dict[str, dict[str, str]]]:
    """更新源里的：{插件名: {版本: {wheel, web}}}。"""
    told = json.loads(file.read_bytes() if file else ask(SOURCE, "-H", "Accept: application/vnd.github.raw"))
    return {name: x["versions"] for name, x in told["plugins"].items()}


def pick(name: str, stay: str, now: dict[str, str], known: dict[str, dict[str, dict[str, str]]]) -> tuple[str, str, str]:
    """（版本，后端包的哈希，前端包的哈希）。更新源里有的照更新源，还要和 Releases 写的一样；没有的，不写明就不动。"""
    if name not in known and not stay:
        return now["version"], now["sha256"], now["web"]
    version = stay or max(known[name], key=lambda v: tuple(map(int, v.split("."))))
    version, sha = release(name, version)
    wheel, web = sha[f"eavekit_{name}-{version}+eave-py3-none-any.whl"], sha[f"eavekit-{name}-web-{version}.tgz"]
    if name in known and (known[name].get(version, {}).get("wheel"), known[name].get(version, {}).get("web")) != (wheel, web):
        sys.exit(f"{name} {version} 不在更新源里，或者和更新源里的哈希不一样")
    return version, wheel, web


def pull(folder: Path) -> None:
    """名单里的都下载到 folder，哈希对得上的不再下载。插件要的窗闩公开的包仓库里没有，它也不发 Releases，拿最新的代码。"""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sunlatch.tar.gz").write_bytes(ask("repos/eavekit/sunlatch/tarball/main"))

    def one(repo: str, tag: str) -> None:
        files = assets(repo, tag)[1]
        for name, sha in sums(take(repo, files["SHA256SUMS"])).items():
            file = folder / name
            if not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest() != sha:
                file.write_bytes(take(repo, files[name]))
                if hashlib.sha256(file.read_bytes()).hexdigest() != sha:
                    file.unlink()
                    sys.exit(f"下载的 {name} 和哈希对不上，已经删掉")

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda x: one(f"eavekit-plugin-{x[0]}", f"v{x[1]}"), listed().items()))


def listed() -> dict[str, str]:
    """名单里现在写着的版本。"""
    return {name: x["version"] for name, x in tomllib.loads(FILE.read_text("utf-8"))["plugins"].items()}


def main() -> None:
    if sys.argv[1:] == ["--try"]:
        return attempt()
    words, file = sys.argv[1:], None
    if words[:1] == ["--from"]:
        file, words = Path(words[1]), words[2:]
    stay, before = dict(x.split("=") for x in words), tomllib.loads(FILE.read_text("utf-8"))["plugins"]
    known = shelf(file)
    if odd := set(stay) - set(PLUGINS):
        sys.exit(f"没有这个插件：{'、'.join(sorted(odd))}")
    out = ["# 官方名单，由 tools/official.py 生成，不要手改。这些版本装在一起试过。\n"]
    with ThreadPoolExecutor(6) as pool:
        picked = dict(zip(PLUGINS, pool.map(lambda n: pick(n, stay.get(n, ""), before.get(n, {}), known), PLUGINS), strict=True))
    for name, (title, about, on, fixed) in PLUGINS.items():
        was, (version, wheel, web) = before.get(name, {}), picked[name]
        if version != was.get("version"):
            print(f"{title} {was.get('version', '没有')} → {version}")
        out.append(f'[plugins.{name}]  # {title}：{about}\nversion = "{version}"\nsha256 = "{wheel}"\nweb = "{web}"\non = {str(on).lower()}\n')
        if fixed:
            out[-1] += "fixed = true\n"
        if name == "safety":
            out[-1] += 'args = { key = "secret:safety_key" }\n'
    FILE.write_text("\n".join(out), "utf-8", newline="\n")
    print(f"写好 {len(PLUGINS)} 个")


def attempt() -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        few = 'official = true\n[plugins.login]\nsettings = { login_origin = "https://admin.example.com" }\n[secrets]\nsafety_key = "file:key"\n'
        (root / "few.toml").write_text(few)
        (root / "all.toml").write_text(few + "".join(f"[plugins.{n}]\n" for n in PLUGINS if n != "login"))
        (root / "try.py").write_text(TRY, "utf-8")
        subprocess.run([sys.executable, "-m", "eavekit.site", str(root / "few.toml"), "--new-key", "safety_key"], cwd=ROOT, check=True)
        vendor, python = Path.home() / ".cache/eavekit-official", root / ("env/Scripts/python.exe" if os.name == "nt" else "env/bin/python")
        pull(vendor)
        subprocess.run([sys.executable, "-m", "eavekit.site", str(root / "all.toml"), "--get", str(vendor)], cwd=ROOT, check=True)  # 都下载好了，这里再按名单的哈希核对一遍
        subprocess.run([sys.executable, "-m", "venv", str(root / "env")], check=True)
        wheels = [str(vendor / f"eavekit_{n}-{version}+eave-py3-none-any.whl") for n, version in listed().items()]
        subprocess.run([str(python), "-m", "pip", "install", "-q", "--find-links", str(vendor), str(ROOT), str(vendor / "sunlatch.tar.gz"), "httpx", *wheels], check=True)
        subprocess.run([str(python), str(root / "try.py"), folder], check=True, cwd=folder)


if __name__ == "__main__":
    main()
