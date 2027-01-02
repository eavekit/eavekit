# Upgrading

[简体中文](../upgrade.md) | English

## Upgrade a plugin on your site

1. Read the changelog for this version: which protocol it needs, whether it has upgrade steps, and whether you can roll back.
2. Back up the database, and make sure you've really restored from a backup once.
3. Replace the package and its hash in `vendor/`, and run it in a test environment.
4. Check what `kit.plan()` would do, stop the old version, run `kit.prepare()`, and start the new one. You're done only when `kit.check()` reports no error.

To keep downtime short: if there are no steps with `when="start"`, you can run `kit.prepare(start=False)` while the old version is still running, then switch. If there are, those steps are left for later. Stop the old version and run `kit.prepare()` again.

**If it fails**: the step that failed has been undone, and the ones before it are kept. Fix the problem and run it again, and it continues from the failed step. On SQLite this works only if the engine is wrapped in `fit(engine)`. If it isn't, restore from the backup and start again. **MySQL and MariaDB can't undo changes to table structure**, so always back up before upgrading on them.

**To roll back**: if only tables and columns were added, just switch back to the old version. If columns were dropped or renamed, you can't go back except by restoring from a backup.

## Change tables as a plugin author

| To | Do this |
|---|---|
| Add a table | Add it to the definition |
| Add a column | Add it to the definition, nullable or with a `server_default` |
| Add an index, change a type, move data | Write a `Migration` |
| Drop or rename a column | Take two versions: first stop using it in code, then write `Migration(..., when="start")` in the next version |

It looks like this:

```python
from eavekit import Kit, Migration, Plugin
from sqlalchemy import Column, Integer, MetaData, String, Table, insert, select, text

from mysite import Site

meta = MetaData()
teas = Table("tea_kinds", meta, Column("id", Integer, primary_key=True), Column("name", String(40), nullable=False),
             Column("hot", Integer, nullable=False, server_default="1"))


def first_tea(db):
    db.execute(insert(teas).values(name="Plain water"))


def index_name(db):
    db.execute(text("CREATE INDEX tea_kinds_name ON tea_kinds (name)"))


class Tea(Plugin):
    name = "tea"
    protocol = "0.1"
    metadata = meta
    migrations = (Migration("first", first_tea, new_site=True), Migration("index", index_name))


kit = Kit(Site(), [Tea()])
kit.prepare()
kit.prepare()
with kit.host.session() as db:
    assert db.scalars(select(teas.c.name)).all() == ["Plain water"]
```

However many times you run `prepare`, the result is the same. Finished steps are recorded in the `plugin_migrations` table. Once a step is published, don't rename it, delete it or change its order.

On a site that has just installed the plugin, tables are created in their latest form and past steps don't run. So `index` above doesn't run on a new site. **The index has to be in the table definition too**, or the two kinds of site end up different:

```python
from sqlalchemy import Index

Index("tea_kinds_name", teas.c.name)
```

For steps that new sites need too, such as adding initial data or moving data from old tables elsewhere, write `new_site=True`. When moving from old tables, allow for those tables not existing.

[Test](test-a-plugin.md#what-to-test) both paths: installing this version on an empty database, and installing the previous version, adding data, then upgrading.

## Protocol upgrades

While the protocol is 0.x, a different minor version means it's incompatible, so the framework and all plugins have to change together. Look in the [changelog](../../CHANGELOG.md) (Chinese) for what replaces the old form, change everything, then deploy it all at once.
