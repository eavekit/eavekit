"""发布说明从更新日志里取：把 plugin.yml 里那一段程序拿出来，对着几种写法跑一遍。"""

import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
STEP = re.search(r"取出这一版的发布说明.*?<<'P'\n(.*?)^ +P$", (ROOT / ".github/workflows/plugin.yml").read_text("utf-8"), re.M | re.S)
LOG = "# 更新日志\n\n## 0.1.10 - 2026-12-31\n\n**更新内容**\n\n- 十。\n\n## 0.1.1 - 2026-12-30\n\n- 一。\n"


@pytest.fixture
def take(tmp_path):
    def run(version, tag="", **files):
        (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{version}+eave"\n', "utf-8")
        for name, text in files.items():
            (tmp_path / f"{name}.md").write_text(text, "utf-8")
        env = {**os.environ, "TAG": tag, "PYTHONUTF8": "1"}
        done = subprocess.run([sys.executable, "-c", textwrap.dedent(STEP[1])], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
        return (tmp_path / "notes.md").read_text("utf-8") if done.returncode == 0 else done.stderr

    return run


def test_takes_only_this_version(take):
    assert take("0.1.10", "v0.1.10", CHANGELOG=LOG) == "**更新内容**\n\n- 十。\n"
    assert take("0.1.1", "v0.1.1", CHANGELOG=LOG) == "- 一。\n"


def test_old_plugins_keep_it_in_the_readme(take):
    readme = "# 便签\n\n## 升级记录\n\n### 0.2.0\n\n新的。\n\n### 0.1.0\n\n旧的。\n\n## 动手改\n\n别的。\n"
    assert take("0.2.0", "v0.2.0", README=readme) == "新的。\n" and take("0.1.0", README=readme) == "旧的。\n"


def test_stops_when_nothing_is_written(take):
    assert "没有写 0.1.2 改了什么" in take("0.1.2", CHANGELOG=LOG)
    assert "没有写 0.1.2 改了什么" in take("0.1.2", CHANGELOG="## 0.1.2 - 2026-12-31\n\n" + LOG[LOG.index("## "):])


def test_unreleased_cannot_be_tagged(take):
    text = "## 0.3.0 - 未发布\n\n- 三。\n"
    assert take("0.3.0", CHANGELOG=text) == "- 三。\n"
    assert "未发布" in take("0.3.0", "v0.3.0", CHANGELOG=text) and "改成发布日期" in take("0.3.0", "v0.3.0", CHANGELOG=text)
