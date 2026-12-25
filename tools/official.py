"""官方名单。改 PLUGINS 里的版本，再跑：

python tools/official.py          照各仓库 Releases 的哈希重写 eavekit/official.toml
python tools/official.py --try    下载，装进临时的环境，默认开的和全部打开的各装配一遍
"""

import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
FILE = ROOT / "eavekit/official.toml"
# 名字: (中文名, 一句话, 版本, 默认开不开, 能不能在后台关)
# 网站上线还没写入口点，等它出新版再放进来；安全防护和插件管理发版后也放进来，默认开
PLUGINS = {
    "login": ("登录", "通行密钥、动态码，不用密码", "0.2.1", True, True),
    "backup": ("备份", "加密备份、恢复演练、异地备份", "0.2.1", True, False),
    "sso": ("单点登录", "别的程序用这里的账号登录", "0.2.1", False, False),
    "mail": ("邮件", "往一个邮箱寄信，别的插件用它", "0.2.1", False, False),
    "alerts": ("告警", "哪里不对，马上通知", "0.2.1", False, False),
    "comments": ("评论", "网站上的评论，先审后发", "0.2.1", False, False),
    "publish": ("发布", "把内容送到 GitHub 仓库", "0.2.2", False, False),
    "writing": ("写作", "在后台写文章，配合发布用", "0.2.2", False, False),
    "visits": ("访问统计", "每天多少人来，不记名", "0.1.1", False, False),
    "transfer": ("快传", "同一个网里的设备传文件", "0.1.2", False, False),
}
TRY = '''
import sys
from pathlib import Path
from types import SimpleNamespace
from eavekit import Kit, site, testing

class Vault:
    seal = staticmethod(lambda use, text: text)
    open = staticmethod(lambda use, text: text)
    tag = staticmethod(lambda use, value: "0" * 32)

safety = SimpleNamespace(limiter=lambda n, s: SimpleNamespace(hit=lambda who: True), banned=lambda db, who: False, strike=lambda *a, **k: None, ban=lambda *a, **k: {})
folder = Path(sys.argv[1])
for name in ("few", "all"):
    here = site.read(folder / f"{name}.toml")
    host = testing.Site(folder, {"people", "storage", "step_up"})
    host.stored |= here.settings
    kit = Kit(host, here.plugins(), {"vault": Vault(), "safety": safety})
    kit.prepare()
    kit.router()
    kit.start()
    kit.stop()
    assert kit.pending() == []
    print(name, [p.name for p in kit.plugins], "关着", sorted(here.spare()), "不能关", sorted(here.fixed))
    kit.host.engine().dispose()
'''


def sums(name: str, version: str) -> dict[str, str]:
    for wait in (1, 3, 5, 0):  # 网络不稳时再试
        got = subprocess.run(["gh", "release", "download", f"v{version}", "-R", f"eavekit/eavekit-plugin-{name}", "-p", "SHA256SUMS", "-O", "-"], capture_output=True, text=True)
        if got.returncode == 0:
            return {file: sha for sha, file in (line.split() for line in got.stdout.splitlines())}
        time.sleep(wait)
    sys.exit(f"取不到 {name} {version} 的哈希：{got.stderr}")


def main() -> None:
    if sys.argv[1:] == ["--try"]:
        return attempt()
    out = ["# 官方名单，由 tools/official.py 生成，不要手改。这些版本装在一起试过。\n"]
    for name, (title, about, version, on, fixed) in PLUGINS.items():
        sha = sums(name, version)
        web = sha[f"eavekit-{name}-web-{version}.tgz"]
        wheel = sha[f"eavekit_{name}-{version}+eave-py3-none-any.whl"]
        out.append(f'[plugins.{name}]  # {title}：{about}\nversion = "{version}"\nsha256 = "{wheel}"\nweb = "{web}"\non = {str(on).lower()}\n')
        if fixed:
            out[-1] += "fixed = true\n"
        if name == "safety":
            out[-1] += 'args = { key = "secret:safety_key" }\n'
    FILE.write_text("\n".join(out), "utf-8")
    print(f"写好 {len(PLUGINS)} 个")


def attempt() -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        few = 'official = true\n[plugins.login]\nsettings = { login_origin = "https://admin.example.com" }\n'
        (root / "few.toml").write_text(few)
        (root / "all.toml").write_text(few + "".join(f"[plugins.{n}]\n" for n in PLUGINS if n != "login"))
        (root / "try.py").write_text(TRY, "utf-8")
        vendor, python = Path.home() / ".cache/eavekit-official", root / "env/bin/python"
        subprocess.run([sys.executable, "-m", "eavekit.site", str(root / "few.toml"), "--get", str(vendor)], cwd=ROOT, check=True)
        subprocess.run([sys.executable, "-m", "venv", str(root / "env")], check=True)
        wheels = [str(vendor / f"eavekit_{n}-{x[2]}+eave-py3-none-any.whl") for n, x in PLUGINS.items()]
        subprocess.run([str(python), "-m", "pip", "install", "-q", "--find-links", str(vendor), str(ROOT), "httpx", *wheels], check=True)
        subprocess.run([str(python), str(root / "try.py"), folder], check=True, cwd=folder)


if __name__ == "__main__":
    main()
