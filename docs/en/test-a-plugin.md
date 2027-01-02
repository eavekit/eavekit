# Test a plugin

[简体中文](../test-a-plugin.md) | English

The framework comes with a fake site, so you can install a plugin in it and start testing. The template already has the checks that every plugin must pass (`tests/test_rules.py`), so you only write your own.

```bash
pytest                              # SQLite, a few seconds
(cd web && node --test)             # front end
```

Then run them again on PostgreSQL, MySQL and MariaDB, because each behaves differently. **This wipes the database**, so point it only at an empty one kept for testing:

```bash
EAVEKIT_TEST_DB=postgresql+psycopg://user:password@127.0.0.1/empty pytest
EAVEKIT_TEST_DB="mysql+pymysql://user:password@127.0.0.1/empty?charset=utf8mb4" pytest   # the same for MariaDB
```

A database that has been wiped gets a marker table, `eavekit_test`. If a database has other tables but not this one, it's never wiped and you get an error, so a wrong address can't touch real data. A database you used for tests before this rule existed gives the same error. Drop it and create it again.

## The fake site

`eavekit.testing` is for tests only and needs `httpx`. `lab` creates the tables, starts the plugin, and stops it when you're done:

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

| Write | To get |
|---|---|
| `lab.client()` | Someone who isn't signed in |
| `lab.client("")` | Someone signed in with no permissions |
| `lab.client("notes:edit", id=2)` | User 2, who has this permission |
| `lab.site.stored["notes_max"] = 1` | A changed setting |
| `lab.site.session()` | A database session |
| `lab.site.verified = False` | Identity not verified, so `step_up` doesn't let them through |
| `lab.site.audits`, `lab.site.notices` | The actions logged and the notifications sent |
| `lab.kit.settle()` | Waits until everything that runs after a commit is done |
| `testing.lab(tmp_path, Desk(), provide={"mail": Fake()})` | A fake version of another plugin's capability |

It has only one database connection. A request that takes two gets stuck and fails after a few seconds, so problems that normally appear only under load show up here.

## What to test

These use Notes as the example, and all of them run as they are.

**Who gets in and who doesn't.** Every route needs this. The framework can't do it for you.

```python
@pytest.mark.parametrize("who,status", [(None, 401), ("", 403), ("notes:edit", 200)])
def test_who_may_write(lab, who, status):
    assert lab.client(who).post("/notes", json={"text": "x"}).status_code == status


def test_anyone_may_count(lab):
    assert lab.client().get("/notes/count").status_code == 200
```

If people may change only what's theirs, add one more: try it with another `id`, and it must be refused.

**Whether settings work.**

```python
def test_full(lab):
    lab.site.stored["notes_max"] = 1
    assert lab.client("notes:edit").post("/notes", json={"text": "x"}).json() == {"ok": False}
```

**Whether it's easy to maintain.**

```python
def test_easy_to_maintain(lab):
    assert check.problems(lab.kit) == []
```

**Functions for others don't commit.**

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

**Existing sites can upgrade.** Set up the previous version's tables and data, upgrade to this version, and check that the data is still there and the steps ran.

```python
def test_upgrade(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as c:
        c.execute(text("CREATE TABLE jar (id INTEGER PRIMARY KEY, name VARCHAR(20))"))
        c.execute(text("INSERT INTO jar (name) VALUES (' sugar ')"))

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
        assert db.execute(select(jar)).one() == (1, "sugar", 1)
```

**It can be disabled and enabled again.** The template has this one. If your plugin starts threads, takes a port or keeps a cache, add a test that `stop` cleans up everything.

**No dead IDs are left after a cleanup event.** You need this only if the plugin stores the IDs of things that belong to others.

## Whether a route went missing

People depend on the routes you've published. Save a list now and compare against it later:

```bash
python -m eavekit.check notes:kit --api api.json --save
python -m eavekit.check notes:kit --api api.json
```

If a route is missing, it says which one and exits with a non-zero code, so you can use it directly in CI.
