# 怎么测一个插件

模板里已经带着一个假站点（`tests/conftest.py`）和每个插件都要过的几条（`tests/test_rules.py`），你只管写自己的。

```bash
pytest                              # SQLite，几秒
(cd web && node --test)             # 前端
```

换成 PostgreSQL 再测一遍，两种数据库的脾气不一样。它会清空那个库的 `public`，只能指向空库：

```bash
EAVEKIT_TEST_DB=postgresql+psycopg://用户:密码@127.0.0.1/空库 pytest
```

## 现成的帮手

| 名字 | 干什么 |
|---|---|
| `site` | 假站点。`site.stored["notes_max"] = "1"` 改设置，`site.session()` 开会话 |
| `kit` | 建好表、启动了的 `Kit`，测完自动停 |
| `client` | 请求头 `x-can` 里写着有哪些权限，去掉就是没登录 |
| `check.problems(kit)` | 说明和代码对不对得上，有没有伸手到别人家里 |
| `check.no_commit(db)` | 包住给别人用的函数，它自己提交就报错 |
| `kit.settle()` | 等「提交成功以后再做」的事做完 |

假站点只给一个数据库连接，一个请求占了两个就会卡住，几秒后报错。人多时才会出的毛病，在这里就现形。

## 该测什么

拿便签当例子。这一段能直接跑：

```python
import pytest
from eavekit import Kit, Migration, Plugin, check
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, insert, select, text
from sqlalchemy.orm import Session

from mysite import Site
from notes import Notes, kit as example


@pytest.fixture
def web():
    kit = Kit(Site(), [Notes()])
    kit.prepare()
    app = FastAPI()
    app.include_router(kit.router())
    return TestClient(app)
```

**谁能进，谁进不来。** 每个接口都要有，这是框架替不了你的。

```python
def test_who_may(web):
    assert web.get("/notes/count").status_code == 200
    assert web.post("/notes", json={"text": "x"}).status_code == 401
    assert web.post("/notes", json={"text": "x"}, headers={"x-key": "owner"}).status_code == 200
```

有「只能动自己的」这种规矩时，再加一条：用另一个人的身份去改，要被拒绝。

**好不好维护。**

```python
def test_easy_to_maintain():
    assert check.problems(example) == []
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
