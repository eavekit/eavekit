# 怎么测一个插件

简体中文 | [English](en/test-a-plugin.md)

框架带着一个假站点，装上插件就能测。模板里每个插件都要过的几条（`tests/test_rules.py`）也写好了，你只管写自己的。

```bash
pytest                              # SQLite，几秒
(cd web && node --test)             # 前端
```

换成 PostgreSQL、MySQL、MariaDB 再各测一遍，它们的脾气不一样。**会清空那个库**，只能指向专门测试用的空库：

```bash
EAVEKIT_TEST_DB=postgresql+psycopg://用户:密码@127.0.0.1/空库 pytest
EAVEKIT_TEST_DB="mysql+pymysql://用户:密码@127.0.0.1/空库?charset=utf8mb4" pytest   # MariaDB 也这样写
```

清过的库会留一张记号表 `eavekit_test`。库里有别的表、又没有这张的，一律不清，直接报错，地址写错了也碰不到正式的数据。以前测试用过的库会报这个错，删掉重建一次就好。

## 现成的假站点

`eavekit.testing` 只在测试里用，要装 `httpx`。`lab` 建好表、启动插件，用完关掉：

```python
import pytest
from eavekit import Kit, Migration, Plugin, check, testing
from notes import Notes
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, insert, select, text
from sqlalchemy.orm import Session

from mysite import Site


@pytest.fixture
def lab(tmp_path):
    with testing.lab(tmp_path, Notes()) as it:
        yield it
```

| 写法 | 得到什么 |
|---|---|
| `lab.client()` | 没登录的人 |
| `lab.client("")` | 登录了，什么权限也没有 |
| `lab.client("notes:edit", id=2)` | 有这个权限的 2 号 |
| `lab.site.stored["notes_max"] = 1` | 改设置 |
| `lab.site.session()` | 开一个会话 |
| `lab.site.verified = False` | 没验证过身份，`step_up` 不放行 |
| `lab.site.audits`、`lab.site.notices` | 记过哪些操作，发过哪些通知 |
| `lab.kit.settle()` | 等「提交成功以后再做」的事做完 |
| `testing.lab(tmp_path, Desk(), provide={"mail": Fake()})` | 别的插件的能力，自己给个假的 |

它只有一条数据库连接，一个请求占了两条就会卡住，几秒后报错。人多时才会出的毛病，在这里就现形。

## 该测什么

拿便签当例子，都能直接跑。

**谁能进，谁进不来。** 每个接口都要有，这是框架替不了你的。

```python
@pytest.mark.parametrize("who,status", [(None, 401), ("", 403), ("notes:edit", 200)])
def test_who_may_write(lab, who, status):
    assert lab.client(who).post("/notes", json={"text": "x"}).status_code == status


def test_anyone_may_count(lab):
    assert lab.client().get("/notes/count").status_code == 200
```

有「只能动自己的」这种规矩时，再加一条：换个 `id` 去改，要被拒绝。

**设置管不管用。**

```python
def test_full(lab):
    lab.site.stored["notes_max"] = 1
    assert lab.client("notes:edit").post("/notes", json={"text": "x"}).json() == {"ok": False}
```

**好不好维护。**

```python
def test_easy_to_maintain(lab):
    assert check.problems(lab.kit) == []
```

**给别人用的函数不自己提交。**

```python
items = Table("jar_items", MetaData(), Column("id", Integer, primary_key=True))


def put(db):
    db.execute(insert(items))


def test_put_does_not_commit():
    engine = create_engine("sqlite://")
    items.metadata.create_all(engine)
    with Session(engine) as db, check.no_commit(db):
        put(db)
```

**老站点升得上来。** 放上一版的表和数据，升到这一版，数据还在，步骤也做了。

```python
def test_upgrade(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as c:
        c.execute(text("CREATE TABLE jar (id INTEGER PRIMARY KEY, name VARCHAR(20))"))
        c.execute(text("INSERT INTO jar (name) VALUES (' 糖 ')"))

    class Old(Site):
        def engine(self):
            return engine

        def session(self):
            return Session(engine)

    meta = MetaData()
    jar = Table("jar", meta, Column("id", Integer, primary_key=True), Column("name", String(20)),
                Column("size", Integer, server_default="1", nullable=False))

    class Jar(Plugin):
        name = "jar"
        protocol = "0.1"
        metadata = meta
        migrations = (Migration("trim", lambda db: db.execute(text("UPDATE jar SET name = trim(name)"))),)

    kit = Kit(Old(), [Jar()])
    kit.prepare()
    assert kit.pending() == []
    with Session(engine) as db:
        assert db.execute(select(jar)).one() == (1, "糖", 1)
```

**停了还能再开。** 模板里已经有。开线程、占端口、存缓存的插件，自己再加一条，确认 `stop` 收拾干净了。

**收到清理类的事件后，没有剩下失效的编号。** 存了别人编号的插件才要。

## 接口有没有少

发布过的接口有人在用。先存一份清单，以后拿来比：

```bash
python -m eavekit.check notes:kit --api api.json --save
python -m eavekit.check notes:kit --api api.json
```

少了哪个，它会说出来，退出码不是 0，可以直接放进自动检查。
