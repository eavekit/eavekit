"""用这里的框架，把全部插件的测试各跑一遍。发版前跑：每个插件平时只和自己带的旧框架一起测。

python tools/together.py                         取各仓库最新的 main，放在 ~/.cache/eavekit-together
python tools/together.py --here ..               不取，用这个文件夹里现成的，还没提交的改动也算
python tools/together.py --only mail,alerts      只跑这几个，别的照样装上
python tools/together.py --pg postgresql+psycopg://postgres@127.0.0.1:5432
                                                 再用 PostgreSQL 跑一遍。要能建库，每个插件一个 eavekit_try_名字，每次删掉重建

python tools/together.py --mysql mysql+pymysql://root:密码@127.0.0.1:3306
                                                 同上，MySQL。MariaDB 写 --maria，两个能一起写

要 gh（登录过）、git、node、npm。日志在 --logs 写的文件夹，不写就放临时文件夹。有一个没过，退出码就是 1。
"""

import argparse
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
HEAD = "eavekit-plugin-"
ALONE = ("manager",)  # 它的测试要一个没装别的插件的环境，不然都算“站点自己已经装了”
CACHE = Path.home() / ".cache/eavekit-together"
MAKE = """
import sys
from sqlalchemy import create_engine, text
pg = sys.argv[1].startswith("postgresql")
with create_engine(sys.argv[1] + ("/postgres" if pg else "/"), isolation_level="AUTOCOMMIT").connect() as c:
    c.execute(text(f"DROP DATABASE IF EXISTS {sys.argv[2]}" + (" WITH (FORCE)" if pg else "")))
    c.execute(text(f"CREATE DATABASE {sys.argv[2]}" + ("" if pg else " CHARACTER SET utf8mb4 COLLATE utf8mb4_bin")))
"""


def run(*what, **more) -> None:
    subprocess.run([str(w) for w in what], check=True, **more)


def fetch() -> Path:
    """窗闩和全部插件最新的 main。这个文件夹只给这里用，里面改过的会被盖掉。"""
    got = subprocess.run(["gh", "api", "search/repositories?q=org:eavekit+archived:false&per_page=100", "-q", ".items[].name"], capture_output=True, text=True, check=True)
    CACHE.mkdir(parents=True, exist_ok=True)

    def one(name: str) -> None:
        home = CACHE / name
        if not home.exists():
            run("git", "clone", "-q", "--depth", "1", f"https://github.com/eavekit/{name}", home)
        run("git", "-C", home, "fetch", "-q", "--depth", "1", "origin", "main")
        run("git", "-C", home, "checkout", "-q", "-f", "--detach", "FETCH_HEAD")

    names = [n for n in got.stdout.split() if n == "sunlatch" or n.startswith(HEAD) and n != f"{HEAD}template"]
    for old in CACHE.iterdir():
        if old.name not in names:
            sys.exit(f"{old} 不在组织的仓库里了，看看还要不要，不要就删掉它再来")
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(one, names))
    return CACHE


def env(home: Path, sunlatch: Path, plugins: list[Path]) -> Path:
    """一个新环境，装上这里的框架和给的插件。插件之间互相要的，也从给的里面找。"""
    run(sys.executable, "-m", "venv", home)
    python = home / "bin/python"
    each = [x for p in plugins for x in ("-e", f"{p}[dev]")]
    got = subprocess.run([str(x) for x in (python, "-m", "pip", "install", "-q", "-e", f"{ROOT}[dev]", sunlatch, *each)], capture_output=True, text=True)
    if got.returncode:
        sys.exit(f"装不到一起：\n{got.stdout}{got.stderr}")
    return python


def ways(python: Path, repo: Path, others: dict[str, str], vue: Path) -> list[tuple]:
    """一个插件要跑哪几遍：(名字, 哪一遍, 命令, 在哪跑, 环境变量)。"""
    name, tests = repo.name.removeprefix(HEAD), [str(python), "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    out = [(name, "SQLite", tests, repo, {})]
    for kind, url in others.items():
        run(python, "-c", MAKE, url, f"eavekit_try_{name}")
        out.append((name, kind, tests, repo, {"EAVEKIT_TEST_DB": f"{url}/eavekit_try_{name}{'' if kind == 'PostgreSQL' else '?charset=utf8mb4'}"}))
    if (repo / "web/package.json").exists():
        out.append((name, "前端", ["node", "--test"], repo / "web", {}))
        out.append((name, "认前端", ["node", str(ROOT / "tools/front.mjs"), str(repo / "web"), str(vue)], repo / "web", {}))
    return out


def test(logs: Path, name: str, way: str, what: list[str], where: Path, more: dict[str, str]) -> bool:
    file, start = logs / f"{name}-{way}.txt", time.time()
    around = {k: v for k, v in os.environ.items() if k != "EAVEKIT_TEST_DB"}
    with file.open("w", encoding="utf-8") as log:
        good = subprocess.run(what, cwd=where, env={**around, **more}, stdout=log, stderr=subprocess.STDOUT).returncode == 0
    lines = [x for x in file.read_text("utf-8", "replace").splitlines() if x.strip()]
    last = next((x.strip("# ℹ") for x in lines if x.startswith(("# pass", "ℹ pass"))), "") if way == "前端" else lines[-1].strip("= ") if lines else ""
    print(f"{'过了' if good else '没过'}  {name}  {way}  {last}  {time.time() - start:.0f} 秒", flush=True)
    return good


def stale(repos: list[Path]) -> list[str]:
    """官方名单里落后的、没写进去的。"""
    told = tomllib.loads((ROOT / "eavekit/official.toml").read_text("utf-8"))["plugins"]
    have = {r.name.removeprefix(HEAD): json.loads((r / "web/package.json").read_text("utf-8"))["version"] for r in repos if (r / "web/package.json").exists()}
    return [f"{n} 名单里是 {told[n]['version'] if n in told else '没有'}，仓库是 {v}" for n, v in sorted(have.items()) if told.get(n, {}).get("version") != v]


def main() -> int:
    parser = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter, description=__doc__)
    parser.add_argument("--here", type=Path)
    parser.add_argument("--only", default="")
    parser.add_argument("--pg", default="")
    parser.add_argument("--mysql", default="")
    parser.add_argument("--maria", default="")
    parser.add_argument("--logs", type=Path)
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 2, 4), help="同时跑几个")
    args = parser.parse_args()
    folder = (args.here or fetch()).resolve()
    repos = sorted(folder.glob(f"{HEAD}*"))
    names = {r.name.removeprefix(HEAD) for r in repos}
    only = {x for x in args.only.split(",") if x} or names
    if not repos or only - names:
        parser.error(f"{folder} 里没有 {'、'.join(sorted(only - names)) or '插件'}")
    others = {k: v.rstrip("/") for k, v in (("PostgreSQL", args.pg), ("MySQL", args.mysql), ("MariaDB", args.maria)) if v}
    logs = (args.logs or Path(tempfile.mkdtemp(prefix="eavekit-together-"))).resolve()
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        python = env(Path(temp) / "all", folder / "sunlatch", repos)
        alone = {n: env(Path(temp) / n, folder / "sunlatch", [folder / f"{HEAD}{n}"]) for n in ALONE if n in only}
        run("npm", "install", "--silent", "--no-audit", "--no-fund", "--prefix", temp, "vue@3")
        jobs = [x for r in repos if (n := r.name.removeprefix(HEAD)) in only for x in ways(alone.get(n, python), r, others, Path(temp))]
        jobs.sort(key=lambda x: x[0] not in ALONE)  # 这几个最慢，先跑
        with ThreadPoolExecutor(args.jobs) as pool:
            failed = list(pool.map(lambda x: test(logs, *x), jobs)).count(False)
    print(f"日志在 {logs}")
    for line in stale(repos):
        print(f"官方名单要更新：{line}")
    print(f"{failed} 项没过" if failed else "全过了")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
