# Write a plugin

[简体中文](../write-a-plugin.md) | English

Let's build a “Tea Room” that records how many cups each person has had. The [protocol](../../PROTOCOL.en.md) has the actual rules. This page walks through the steps in order and points out what's easy to get wrong.

## 1. Decide whether it should be a plugin

If you take it away, does everything else still work? Does it have its own data or page? Will other sites use it, or does it need its own on/off switch? If you answer yes to two or more, it's worth a plugin of its own.

First write the “what it does”, “dependencies” and “tables” parts of the [README](../plugin-readme.md) (Chinese). If you can't write them clearly, you probably haven't split things up right.

## 2. Start from the template

Open the [plugin template](https://github.com/eavekit/eavekit-plugin-template), click **Use this template**, name the repository `eavekit-plugin-drinks`, and clone it:

```bash
python rename.py drinks "Tea Room"
pip install vendor/*.whl
pip install --find-links vendor -e '.[dev]'
pytest && (cd web && node --test)
```

The short name `drinks` goes into permissions, settings, table names and URLs. It can't change after you publish, so choose it with care.

```text
README.md       Introduction and instructions, the first thing people see
eavekit_drinks/
  __init__.py   The plugin class: declarations and wiring only
  store.py      Tables and upgrade steps
  service.py    Functions that do the work. They know nothing of HTTP and don't commit
  icon.svg      Icon, optional
tests/          Checks that every plugin must pass, already written
web/            The front-end half
docs/           Banner and longer articles
vendor/         The framework's packages
```

If other plugins will use your small objects later, add an `api.py`. It's the only file that others may import.

## 3. Tables

```python
# eavekit_drinks/store.py
from sqlalchemy import Column, Date, Integer, MetaData, String, Table

meta = MetaData()
cups = Table(
    "drinks_cups",
    meta,
    Column("id", Integer, primary_key=True),
    Column("owner", Integer, nullable=False, index=True),
    Column("day", Date, nullable=False),
    Column("what", String(40), nullable=False),
)
```

- Use your own `MetaData()`, and start table names with the short name.
- To point at something that belongs to others, store only its ID and no foreign key. That way the plugin works on any site.
- The first version needs no upgrade steps, because the framework creates tables from the definition. To change tables later, see [Upgrading](upgrade.md).

## 4. Functions that do the work

```python
# eavekit_drinks/service.py
from datetime import date

from eavekit import Refuse
from sqlalchemy import delete, func, insert, select

from .store import cups


def drink(db, owner: int, what: str, most: int) -> int:
    had = db.scalar(select(func.count()).select_from(cups).where(cups.c.owner == owner, cups.c.day == date.today()))
    if had >= most:
        raise Refuse(f"You've had {had} cups today. Take a break", 409)
    db.execute(insert(cups).values(owner=owner, day=date.today(), what=what[:40]))
    return had + 1


def wash(db) -> None:
    db.execute(delete(cups).where(cups.c.day < date.today()))
```

When something isn't allowed by your rules, raise `Refuse`. People see that sentence as it is. Nothing is committed here. Routes and scheduled tasks do that, so that other plugins can safely call this inside their own transactions.

## 5. Declarations and routes

```python
# eavekit_drinks/__init__.py
from eavekit import Permission, Plugin, Setting, Task
from fastapi import APIRouter, Body

from . import service, store


class Drinks(Plugin):
    name = "drinks"
    title = "Tea Room"
    about = "Counts today's cups and tells you when to stop"
    tags = ("Life",)
    version = "0.1.0"
    protocol = "0.1"
    metadata = store.meta
    permissions = (Permission("drinks:pour", "Pour a cup", "Tea Room"),)
    settings = (Setting("drinks_max", "Cups per day", 3, "You're told to take a break after this many"),)
    tasks = (Task("wash cups", "wash", minutes=60),)

    def wash(self, db):
        service.wash(db)
        db.commit()

    def routers(self):
        host = self.kit.host
        api = APIRouter(prefix="/drinks")

        @api.post("")
        def pour(what: str = Body(embed=True), me=host.user("drinks:pour"), db=host.db()):
            cups = service.drink(db, me.id, what, host.setting("drinks_max"))
            db.commit()
            return {"cups": cups}

        return [api]
```

In `tasks`, the method's name is enough. The framework binds `self` when it runs. Tasks run once as soon as the service starts, which is why this one washes yesterday's cups and not all of them. For everything you can declare, see the [API reference](../api.md#plugin) (Chinese).

To offer the plugin in more than one language, see [the cookbook](../cookbook.md#写成几种语言) (Chinese).

## 6. Try it out

```python
from eavekit import Kit
from eavekit_drinks import Drinks
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mysite import Site

kit = Kit(Site(), [Drinks()])
kit.prepare()
app = FastAPI()
app.include_router(kit.router())
owner = TestClient(app, headers={"x-key": "owner"})

tea = {"what": "Green tea"}
assert [owner.post("/drinks", json=tea).json() for _ in range(3)] == [{"cups": 1}, {"cups": 2}, {"cups": 3}]
assert owner.post("/drinks", json={"what": "Coffee"}).json() == {"detail": "You've had 3 cups today. Take a break"}
assert TestClient(app).post("/drinks", json=tea).status_code == 401
```

`mysite` is [`examples/mysite.py`](../../examples/mysite.py), a small site with a single owner.

## Common mistakes

| If you forget | What happens |
|---|---|
| `db.commit()` | The route reports success, but nothing is saved |
| `host.user()` or `public("reason")` | Startup fails and names the route that doesn't check who's calling |
| To check that the item belongs to this person, not just that they may enter | People can change what belongs to others. The framework can't see this, so test for it |
| To put content in the request body, as with `Body(embed=True)` | Anything in the URL ends up in the access log |
| `host.release(db)` before waiting for an outside service | The connection stays taken, and everyone waits when it's busy |
| Not to open `host.session()` when you already use `host.db()` | One request takes two connections, and requests can deadlock |
| To make a new column nullable or give it a `server_default` | Existing sites fail to upgrade |

## Working with other plugins

Don't import another plugin's code. Say what you need instead. These links are in Chinese:

| To | Use |
|---|---|
| Use another plugin's feature, such as sending mail or storing files | [Capabilities](../cookbook.md#用别人的功能) |
| Put something of yours on someone else's page | [Slots](../cookbook.md#往公共位置放东西) |
| React to something that happened in another plugin | [Events](../cookbook.md#跟着别人做) |
| Do something only after a successful commit, such as refreshing a page | [`kit.after`](../cookbook.md#提交成功以后再做) |
| Handle something only this site knows | Settings and capabilities first. If those don't work, a parameter of the plugin class |

## The front-end half

Provide logic only, without styles. The site writes the page, so the same plugin fits the look of whichever site it's on.

```js
import { definePlugin } from 'eavekit-web'

export const drinksPlugin = ({ blocks = [] } = {}) => definePlugin({ name: 'drinks', protocol: '0.1', blocks })

export const createDrinks = ({ api }) => ({
  pour: async what => (await api.post('/drinks', { what })).cups
})
```

Besides a page of its own, a plugin can have a block in the sidebar, on the home page, in a dialog or in the top bar. See [the cookbook](../cookbook.md#前端让一块能放在几个地方) (Chinese).

## Before you publish

1. Finish the [README](../plugin-readme.md) (Chinese), and draw an icon by following [the icon guide](../icons.md) (Chinese).
2. Write enough [tests](test-a-plugin.md): who gets in, who doesn't, installing, upgrading, disabling and enabling again.
3. If it has to be installed with other plugins, set `project`, `depends` and `suggests`. See [section 3 of the protocol](../../protocol/en/plugin.md#depending-on-other-plugins-trial).
4. To make it installable from the admin panel, follow [section 14 of the protocol](../../protocol/en/package.md#writing-a-plugin-that-can-be-installed-from-the-admin-panel-trial). `pyproject.toml` needs an entry point, which the template already has:

   ```toml
   [project.entry-points."eavekit.plugins"]
   drinks = "eavekit_drinks:Drinks"
   ```

5. [Release it](../release.md) (Chinese).
