# Connect a site

[简体中文](../connect-a-site.md) | English

If your site already has an admin panel, you don't need to start over. Fill in a few functions and plugins can move in.

Below, we connect a shop site with two people from scratch: the boss can do everything, and the helper can only look. Every snippet runs, and together they make a complete site. If you're the only user, copying [`examples/mysite.py`](../../examples/mysite.py) is easier.

## 1. Get the packages

Download the packages from each plugin repository's Releases, put them in your site's `vendor/` together with the framework's, and check the hashes before installing:

```bash
cd vendor && sha256sum -c SHA256SUMS && cd ..
pip install vendor/*.whl
```

Every repository has its own `SHA256SUMS`. Combine their lines into one file. Commit the whole `vendor/` folder to your site's repository, so that the server needs no extra account. These packages aren't on PyPI or npm. Don't run `pip install eavekit-notes`, because a package with that name there isn't ours.

## 2. Write a Host

```python
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import Body, Depends, FastAPI, Header, HTTPException
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, insert, select
from sqlalchemy.orm import Session

from eavekit import Host, Kit, fit, i18n

log = logging.getLogger(__name__)
engine = fit(create_engine("sqlite:///shop.db"))
mine = MetaData()
accounts = Table("accounts", mine, Column("id", Integer, primary_key=True), Column("key", String(40), unique=True),
                 Column("perms", String(200), nullable=False, server_default=""))
stored = Table("site_settings", mine, Column("key", String(80), primary_key=True), Column("value", String(400)))
settings: dict[str, str] = {}


def one_db():
    with Session(engine) as db:
        yield db


def one_user(x_key: str = Header(""), db: Session = Depends(one_db)):
    me = db.execute(select(accounts).where(accounts.c.key == x_key)).one_or_none()
    if me is None:
        raise HTTPException(401, "Sign in first")
    return me


class Shop(Host):
    languages = ("en", "zh-CN")  # the first one is the default

    def engine(self):
        return engine

    def session(self):
        return Session(engine)

    def db(self):
        return Depends(one_db)

    def user(self, *perms):
        def allowed(me=Depends(one_user)):
            if not all(self.can(me, p) for p in perms):
                raise HTTPException(403, "You don't have permission to do this")
            return me

        return Depends(allowed)

    def can(self, user, perm):
        return user.perms == "*" or perm in user.perms.split()

    def setting(self, key, default=None):
        return settings.get(key, default)
```

A real site replaces `one_user` with its own login. The password in a request header is only there to keep the example simple.

- `db()` and `user()` must use **the same** function to get a session. Here both use `one_db`. Otherwise one request takes two connections, and requests wait for each other when it's busy.
- The object that `user()` returns needs an `id`, an integer that never changes. Plugins don't touch anything else on it and pass it back to `can` as it is.
- `setting()` reads from memory only. It can be called at any time, so it mustn't connect to the database.
- Wrap `create_engine` in `fit`. Without it, SQLite can't fully undo half-finished work, and MySQL isn't allowed to start.
- For MySQL or MariaDB, create the database with `CHARACTER SET utf8mb4 COLLATE utf8mb4_bin`, use a URL like `mysql+pymysql://user:password@host/database?charset=utf8mb4`, and install `pymysql`.
- Behind a reverse proxy, override `client_ip`. Otherwise everyone seems to come from the same address.
- If the server's time zone isn't the site's, override `now`. Otherwise “every day at 8 a.m.” runs at some other hour.
- `languages` lists the languages that are turned on. Each request picks one from its `Accept-Language` header. Without this line, plugins speak only Chinese.

Every other function has a default. Write them when you need them. See the [API reference](../api.md#host) (Chinese).

## 3. List the plugins

```python
from notes import Notes

kit = Kit(Shop(), [Notes()])
```

Keep this list in a file of its own. To add or remove a plugin, that's the only place you change. The Notes here come from [`examples/notes.py`](../../examples/notes.py). On a real site, write `from eavekit_notes import Notes`.

## 4. Create the tables

```python
mine.create_all(engine)
assert any("notes_items" in step for step in kit.plan())
kit.prepare()
assert kit.plan() == []
```

`kit.plan()` changes nothing. It lists what would be done next, so look at it before an upgrade.

`kit.prepare()` creates tables, adds columns and runs upgrade steps. Steps that are done don't run again. Only one process runs it at a time.

If the everyday database account shouldn't be able to create tables, run `kit.prepare(engine=...)` from the command line with another account, and have the service call only `kit.check()` when it starts. That changes nothing either. If something is missing, it fails and lists it.

## 5. Routes and the clock

```python
def clock(done):
    while not done.wait(60):
        try:
            kit.tick()  # each task runs on its own, so a slow one doesn't hold up the others
        except Exception:
            log.exception("This round of scheduled tasks failed")


@asynccontextmanager
async def life(_):
    kit.start()
    done = threading.Event()
    ticking = threading.Thread(target=clock, args=(done,), daemon=True)
    ticking.start()
    try:
        yield
    finally:
        done.set()
        kit.stop(patience=8)  # containers wait only 10 seconds by default
        ticking.join(timeout=1)


app = FastAPI(lifespan=life)
app.include_router(kit.router(), prefix="/admin/api")
```

Don't leave out the `try` in `clock`. If the database drops out for a moment, the thread is gone, nothing runs after that, and no page shows it.

`kit.stop(patience=8)` waits up to 8 seconds for work in progress. Stop the kit first, and `tick` stops waiting, so the thread ends quickly. If your tasks often run longer, raise both the container's limit (`stop_grace_period` in Compose) and `patience`.

For now, this is only guaranteed with a single process. With several, each one runs the scheduled tasks.

## 6. Settings and permissions pages

You don't need to copy a list, because every plugin reports its own:

```python
def shown(s):
    value = kit.host.setting(s.key)
    return ("Set" if value else "Not set") if s.secret else value


def just_verified(me) -> bool:
    return True  # a real site checks here whether they've just verified their identity


@app.get("/admin/settings")
def all_settings(me=kit.host.user("site:settings"), accept_language: str = Header("")):
    i18n.use(i18n.pick(accept_language, kit.host.languages))
    return [{"key": s.key, "name": s.name, "help": s.help, "unit": s.unit, "value": shown(s),
             "choices": [{"value": x, "name": s.labels.get(x, str(x))} for x in s.choices]} for s in i18n.local(kit.settings)]


@app.post("/admin/settings/{key}")
def save(key: str, value: str = Body(embed=True), me=kit.host.user("site:settings"), db: Session = Depends(one_db)):
    good, careful = kit.clean_setting(key, value)
    if careful and not just_verified(me):
        raise HTTPException(428, "Verify your identity first")
    if db.execute(stored.update().where(stored.c.key == key).values(value=str(good))).rowcount == 0:
        db.execute(insert(stored).values(key=key, value=str(good)))
    db.commit()
    settings[key] = str(good)
    return {"ok": True}


with Session(engine) as db:
    settings.update({r.key: r.value for r in db.execute(select(stored))})
```

- `kit.clean_setting` checks the range and type. If the value isn't allowed, the person who entered it is told why. An unknown setting returns 404.
- Show a choice by its `name`, and send back its `value`.
- The new value goes in the request body, not in the URL. URLs end up in the access log.
- For passwords and keys, say only whether they're set, and never send the content back to the page. A site with plugins that have secret settings needs the `vault` capability. Seal them before storing, and open them when loading into memory.
- Commit first, then change the copy in memory. Storing text is fine, because it's converted back to the declared type when read.

A permissions page reads `kit.permissions` in the same way. If you have more people and need roles, pass `can` and `who_can` on to a plugin that provides the `access` capability, and write an `everyone` that lists the users. See [section 9 of the protocol](../../protocol/en/site.md#several-users-with-different-permissions-trial). To show how scheduled tasks are doing on a monitoring page, read `kit.task_states`.

## 7. Open the doors

```python
from fastapi.testclient import TestClient

with Session(engine) as db:
    db.execute(insert(accounts), [{"key": "boss", "perms": "*"}, {"key": "helper", "perms": ""}])
    db.commit()

with TestClient(app) as web:
    boss, helper = {"x-key": "boss"}, {"x-key": "helper"}
    url, note = "/admin/api/notes", {"text": "hello"}
    assert web.post(url, json=note).status_code == 401
    assert web.post(url, json=note, headers=helper).status_code == 403
    assert web.post(url, json=note, headers=boss).json() == {"ok": True}

    assert web.get("/admin/settings", headers=helper).status_code == 403
    assert web.post("/admin/settings/notes_max", json={"value": "lots"}, headers=boss).status_code == 422
    assert web.post("/admin/settings/notes_max", json={"value": "2"}, headers=boss).json() == {"ok": True}
    assert web.get("/admin/settings", headers=boss).json()[0]["value"] == 2
    assert web.post(url, json=note, headers=boss).json() == {"ok": False}
```

There was one note to begin with and we added one. The limit is now two, so the third isn't saved. Settings take effect right away, with no restart.

## 8. Front end

```js
import { createKit } from 'eavekit-web'
import { notesPlugin } from 'eavekit-notes-web'
import Notes from './views/Notes.vue'

export const kit = createKit({
  host: { api, can, zone: 'Asia/Shanghai' },
  plugins: [notesPlugin({ blocks: [{ id: 'page', title: 'Notes', component: Notes, path: '/notes', fits: ['page'] }] })]
})
```

Full pages, sidebar items and small blocks on the home page all go in `blocks`. `kit.arrange` works out where each block goes. Those with `page` in `places` go to your site's router and sidebar. You write the pages yourself, in your own style. See [the cookbook](../cookbook.md#前端让一块能放在几个地方) (Chinese). For what `api` and `can` have to do, see [section 10 of the protocol](../../protocol/en/web.md#10-front-end).

Before embedding a plugin's icon in a page, get it with `eavekit.icon.of(plugin)`, which filters it against an allowlist.

## Command line

Plugins can bring their own commands, such as importing old data. Attach them to your site's command-line program:

```python
import argparse

parser = argparse.ArgumentParser(prog="shop")
kit.add_commands(parser.add_subparsers(required=True))
```

They're called as `shop <plugin> <action>`. After `args = parser.parse_args()`, run `args.run(args)`. It returns 0 or nothing on success. Notes has no commands. To write one, see [the cookbook](../cookbook.md#给命令行加个动作) (Chinese).

## Alongside your own migration tool

Each table belongs to one side only. If you use Alembic, have it skip the plugins' tables. Otherwise its automatic comparison generates statements that drop them:

```python
skip = set(kit.tables)


def include_name(name, type_, parent_names):
    return not (type_ == "table" and name in skip)


assert not include_name("notes_items", "table", {}) and include_name("accounts", "table", {})
```

A plugin you've removed still has its tables, so keep them in `skip`.

## Check after moving in

- Call every route without signing in. Everything except public routes returns 401.
- Print `kit.public_routes` and go through it. Should all of them be public?
- Use `kit.polls` and `kit.large_bodies` to adjust your logs and request size limits.
- Remove each plugin on its own. The site still starts.
- Allow only one database connection and click through the pages. Nothing hangs.
- Restore from a backup once. The plugins' data is there too.
