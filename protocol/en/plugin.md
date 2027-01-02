# Writing a plugin

[简体中文](../plugin.md) | English

Sections 3 to 5 of the [protocol](../../PROTOCOL.en.md): how to declare a plugin, how to open routes, and how to upgrade tables. For a step-by-step tutorial, see [Write a plugin](../../docs/en/write-a-plugin.md).

## 3. Declaring a plugin

### What it looks like (settled)

The back end inherits from `Plugin`, and every name it uses is imported from `eavekit`. The site creates the plugin and hands it to `Kit`.

<!-- 片段 -->
```python
from eavekit import Permission, Plugin, Setting
from fastapi import APIRouter


class Notes(Plugin):
    name, title, protocol = "notes", "Notes", "0.1"
    permissions = (Permission("notes:edit", "Write notes", "Notes"),)
    settings = (Setting("notes_max", "Most notes allowed", 50),)

    def routers(self):
        host = self.kit.host                      # The site. Login, permissions, database and settings all come from it
        api = APIRouter(prefix="/notes")

        @api.get("")
        def notes(me=host.user("notes:edit"), db=host.db()):
            return {"most": host.setting("notes_max")}

        return [api]
```

- `self.kit` is the framework and `self.kit.host` is the site. They exist only once the plugin is connected. There's no `self.host`.
- Get `self.kit.host` each time you need it. Don't store it as an attribute of your own, because the framework may connect everything again. See [section 11](package.md#broken-plugins-trial).

### Fields (settled)

Leave out what you don't have. For the parameters of each item, see the [API reference](../../docs/api.md#声明用的小东西) (Chinese).

| Field | Contents |
|---|---|
| `name` | A short English name: lowercase letters, numbers and underscores, starting with a letter, up to 40 characters, unique on the site, never changed after release. It can't be `site`, or the start of a shared name: `approvals`, `file`, `menu`, `monitor`, `project` |
| `title` | The name people see |
| `protocol` | The protocol version it uses |
| `version` | The plugin's own version, such as `"1.2.0"`. The `depends` of other plugins is checked against it, and the check tool compares it with the changelog |
| `metadata`, `migrations` | Its own tables and upgrade steps. See section 5 |
| `permissions` | A series of `Permission(key, name, group)`. Keys start with the short name, such as `notes:edit` |
| `settings` | A series of `Setting(key, name, default, about)`. Keys start with the short name. The default is required and can only be a boolean, a number or text, and it decides the type. For ranges, choices and secrets, see [section 9](site.md#settings-settled) |
| `tasks` | A series of `Task(name, function, minutes=interval)`. Names are unique on the site. The function receives a session, commits by itself, and must be safe to run again |
| `slots`, `on` | Putting things into shared slots and acting on events. Both are `{name: function}`. See [section 6](between.md#6-shared-slots-and-events) |
| `polls` | Routes that are called every few seconds or held open for a long time. Write the full path, with no path parameters |
| `large_bodies` | Routes with very large request bodies, as `(method, path)`. The plugin enforces the limit itself |

If two plugins declare the same permission, setting, table name, scheduled task or object kind, it's an error at startup. So is a circle of `depends`.

### Fields added later (trial)

| Field | Contents |
|---|---|
| `about` | One or two sentences of introduction, shown in Plugin Manager. If you leave it out, the `description` in `pyproject.toml` is used, so you don't need both |
| `tags` | Tags for people to read, such as `("security", "mail")`. At most five, each one word of up to eight characters, written directly as text. An invalid tag is treated as missing, and the check tool and the packaging tool tell you. They have nothing to do with the `needs-`, `uses-` and `gives-` topics on a repository, which are for searching |
| `project`, `depends`, `suggests` | Which repository this is, which plugins must be installed with it, and which ones make it better. See below |
| `needs`, `uses`, `provides` | Capabilities it must have, capabilities it uses if present, and capabilities it offers to others. See [section 7](between.md#7-capabilities) |
| `after`, `emits` | What to do after the other side commits, as `{name: function}`, and the events it sends itself, written as “plugin.action”. See [section 6](between.md#6-shared-slots-and-events) |
| `kinds` | Object kinds. See [section 8](abilities.md#pointing-at-anything-trial) |
| `commands` | Command-line actions. See [section 9](site.md#command-line-trial) |
| `sealed` | Columns sealed with `vault`, as `(table, column, purpose)`. See [section 8](abilities.md#sealed-columns-trial) |
| `essential` | The site can't open normally if it fails to start. See [section 11](package.md#broken-plugins-trial) |

A function in `slots`, `on`, `after`, `tasks`, `kinds` or `commands` can be given as the name of one of the plugin's own methods, such as `Task("Clean up", "clean")`. The framework turns it into the method bound to `self` only when it's used, and doesn't change anything on the plugin. That way you can reach capabilities without module-level state. `slots`, `on`, `after` and `tasks` can also be properties. For example, if the site decides whether to clean up, `tasks` is sometimes empty.

### Languages (trial)

The text a plugin shows to people can be written in several languages. This is optional. Without it, Chinese is shown as before.

- **Text goes in files**: the back end uses `eavekit_<name>/locales/zh-CN.json` and `en.json`, and the front end uses two files with the same names under `web/locales/`. File names are BCP 47 language codes. Each file has a single level of `"key": "text"`. Keys are in English with dots between parts, such as `item.full`. A key stands only for a meaning. Changing the text doesn't change the key.
- **Code contains only keys**: `T = i18n.of(__package__)`, then `T("item.full", most=100)`. Write the key out directly, or in a form whose beginning is visible, such as `T(f"kind.{x}")`. Otherwise the check tool can't find it.
- **The format is a part of ICU MessageFormat**: `{name}`, `{n, number}`, `{n, plural, =0 {…} one {# file} other {# files}}` and `{x, select, a {…} other {…}}`, which can be nested. To show a brace as it is, put it in single quotes: `'{'`. Dates and ordinals aren't supported. A list of names is joined with the Chinese enumeration comma in Chinese and with commas in English. Write each sentence as one entry. Don't join half sentences.
- **Chinese is required**. If another language is missing, Chinese is shown. Official plugins must be complete in both Chinese and English.
- **What `T()` gives you is Chinese**. Databases, logs, the audit log and older sites all get Chinese, and it's translated only when shown. Once you join it with other text, it's plain text and can't be translated any more. The framework translates `Refuse` and `host.notify` for you. Wrap anything a route returns directly in `i18n.local(...)`.
- **Don't translate** values stored in the database, values the code compares, setting keys, the `name` of a scheduled task, action names in the audit log, or logs. If one of them has to be shown, give it a separate name, such as `Task("Clean up", "clean", title=T("task.clean"))`. For the choices of a setting, use `labels`: `Setting("mode", T("mode"), "watch", choices=("watch", "enforce"), labels={"watch": T("mode.watch"), "enforce": T("mode.enforce")})`.
- **The reason a plugin failed to start can be in several languages too**: `KitError(T("need.key"))`, shown by Plugin Manager and the site in the reader's language. This is optional. For errors raised in `start` and in upgrade steps, the reason is shown only if it's written with `T()`. Otherwise only the error type is shown. So don't put keys or connection addresses into text written with `T()`. When you catch one and want to show it to people, use `e.why`, because `str(e)` has only the Chinese.
- **Text that is stored for a while**: keep storing Chinese in the original column, and add a nullable column that stores `i18n.told(text)`. Use `i18n.again` to put it back together when reading. Text passed between plugins may come from a class another plugin wrote itself, so recognize it by whether it has `words`, not with `isinstance`.
- **Don't make decisions based on text meant for people**. Use a separate code.
- **`title` and `about` are still written directly in Chinese**, because the packaging tool reads the source. Put the translations under the keys `plugin.title` and `plugin.about`. The Chinese ones must match the class.
- **Don't add fields to the `plugin.json` of a plugin package**. Released versions of Plugin Manager reject extra ones.

### Methods (settled)

| Method | When |
|---|---|
| `setup(kit)` | Called when the plugin is connected, after the plugins it depends on. If you override it, call `super().setup(kit)` first, or there's no `self.kit`. Only hand out capabilities here. Don't start threads, connect to the outside or fetch other plugins' capabilities. It may be called more than once if the site allows broken plugins to be skipped |
| `routers()` | Called when the site asks for routes. Returns a list of `APIRouter`, even if there's only one |
| `start()` | The service is starting and the tables exist. Open threads and connections here |
| `stop()` | The service is shutting down. It pairs with `start`. It may also be called when `start` didn't finish, so it has to cope with that |

For things only the site knows, try settings and capabilities first. If that really doesn't work, make them parameters of the plugin class that the site passes in when creating it, such as what to search and who can see it. A plugin with parameters can't be installed from the admin panel. See [section 14](package.md#writing-a-plugin-that-can-be-installed-from-the-admin-panel-trial).

### Depending on other plugins (trial)

Write the full project name and a version range. All three fields are written directly as text, so they can be read at packaging time without running any code.

<!-- 片段 -->
```python
project = "eavekit/eavekit-plugin-comments"
depends = ("eavekit/eavekit-plugin-safety >=0.1,<0.2",)    # It doesn't work without this
suggests = ("eavekit/eavekit-plugin-mail >=0.2,<0.3",)     # It works without this too
```

- A range can use `>=`, `<=`, `==`, `!=`, `<` and `>`, several of them separated by commas.
- `depends` is checked at startup. If a plugin is missing or has the wrong version, the error says who asked for it. If the site allows broken plugins to be skipped, this one is skipped.
- If a plugin in `suggests` is missing or has the wrong version, everything still starts. The framework mentions it in the log, and Plugin Manager points it out in its list.
- **What gets installed is decided only by project name, never by looking for a capability**. Capabilities are only for calling at run time, and for searching and filtering.
- To use someone else's plugin instead, the site has to say so: `Kit(..., replace={"original project": "replacement project"})`. If the site itself provides that capability, write `"site"`. The system never swaps plugins on its own, and the version range isn't checked for the replacement.
- If you only need the other side's capability and don't mind who provides it, write only `needs`, not `depends`.

## 4. Routes

### Who can call it (settled)

- Every route has to say who can call it, in one of three ways: `host.user(...)` or `host.short_user(...)`, `host.machine()`, or `dependencies=[public("why it's public")]`. Leaving it out, or making a route both public and login-only, is an error at startup.
- **Only what the site gives you counts**. `recent_user` of a login plugin and the like don't count, so write them together with `host.user()`.
- **Give all routes at once in `routers()`**. You can nest `include_router`, and a `host.user()` or `public()` on an outer level counts too. Routes added later can't be opened, and adding them in `start` is an error at startup, even if they're marked `public`. To serve web pages or files, write regular routes. Using `mount`, `frontend` or other forms that bypass the check is an error at startup.
- Mark a route that checks a signature or token itself as `public`, say in the reason where it's checked, and have a test that an impostor is refused.
- `host.machine()` gives you a `check(name)` that raises `HTTPException` if the caller isn't a registered node. Call it before doing anything else, and don't catch its exception. If a route finishes without ever calling it, the framework raises an error. By then the work is already done, so this only helps you find the omission in tests.
- Being allowed in doesn't mean this particular item is theirs to manage. The plugin has to check “does it belong to them” itself. The framework can't see that.

### The current user (settled)

- Plugins use only `user.id`, an integer that never changes. A site with no user table always gives 1.
- Treat the rest of `user` as opaque, and pass it unchanged to `can`, `audit` and `step_up`.

### Database (settled)

- Routes call `db.commit()` themselves. You may still raise an error after committing, and what was committed stays. Uncommitted changes are lost, and the site may also report them as an error, so don't leave any on purpose.
- A request takes at most one database connection. In a route that uses `host.db()`, don't also open `host.session()`. Call `host.release(db)` before waiting for something outside. For long polling use `host.short_user()`, not `host.db()`.
- Read routes may write to the database too. The site can't assume that GET is read-only.

### Paths and responses (settled)

- If two plugins have a route with the same method and path, it's an error at startup. The names of path parameters don't count as a difference.
- Paths start with the short name. Don't make paths with parameters too broad. For example, `/{path:path}` takes over the routes of plugins after it. If that happens, it's an error at startup.
- Return data, not assembled web pages. After release, paths, response formats and status codes don't change. You can only add optional fields.
- When something can't be done for business reasons, raise `Refuse("a reason for people to read", status)`. The status is 400 if left out. The front end receives `{"detail": "a reason for people to read"}`.

### To be added (draft)

- Allow three kinds of responses that aren't data: file downloads, feeds in standard formats, and public pages generated by the site itself. Generated pages have to be isolated from the admin panel, and scripts in them must not run with a signed-in identity.
- When a fixed path and a path with parameters would block each other, the fixed one comes first.
- Routes meant as AI tools have to be marked separately: the tool's name, its description, whether it only reads or also changes things, and whether the user has to confirm. Anything not marked is never offered.

## 5. Tables and upgrades

### Tables (settled)

- Each plugin uses its own `MetaData()`. New tables start with the plugin's name. Old tables already in use keep their names.
- Don't create foreign keys to other plugins' tables. Store only the ID.
- A plugin's tables are created only by `kit.prepare()`. If the site creates them first, the plugin never counts as a new install.
- The framework only adds missing tables and columns. A new column must be nullable or have a `server_default`. If a type, index or constraint is different, the framework neither notices nor changes it. Before handing an old table to the framework, bring its structure in line, and don't bring the earlier steps with it.

### Upgrade steps (settled)

- `Migration(key, function)` is a one-time step. The function receives a session and doesn't need to commit. The step and its record are in the same transaction, and both are undone if it fails.
- Keys must be unique within the plugin. Finished steps are recorded in the `plugin_migrations` table as `plugin:key`. Released steps are never renamed, deleted or reordered. Upgrades only go forward.
- A step with `when="start"` is one the old version of the service can't cope with, such as dropping a column. `kit.prepare(start=False)` leaves it, and everything after it, until the old version has stopped.
- A **new install** means that the plugin declares tables, none of them exist, and there are no records. Past steps are then recorded as done right away, and the tables are created with the latest structure. A step that new installs need too has `new_site=True`, for example to fill in initial data or to move data from old tables elsewhere. A step that moves data must cope with the old table not existing.

### When upgrades happen (settled)

- `kit.prepare()` does three things in dependency order: create missing tables, add missing columns to existing tables, and run the steps not yet done in the order written.
- You can upgrade from the command line with a different database account, `kit.prepare(engine=...)`. The service then only calls `kit.check()` at startup. It only reads, and raises a `KitError` that lists what's missing.
- **You always have to call one of the two**. `kit.start()` doesn't check by itself whether the database has been upgraded.
- `kit.plan()` lists, without changing anything, what would be created, what would be added and which steps would run. Look at it before upgrading.
- The site's own upgrade tool has to skip the tables in `kit.tables`, which also include the framework's own `plugin_migrations` and `plugin_tasks`.
- Wrap the engine in `fit(engine)` as soon as you create it. It's written the same way for every database. Without it, a failed upgrade step can't be undone on SQLite, and the site won't start on MySQL.
- If two processes upgrade at once, the later one waits. Only SQLite has no such lock.

### Supported databases (trial)

SQLite, PostgreSQL, MySQL 8.4 or later, and MariaDB 10.11 or later. Plugins have to install on whichever one the site chooses, so a plugin **doesn't detect the database itself and doesn't open its own connections**. Where the syntax differs, use `eavekit.sql`:

| To do this | Write this |
|---|---|
| Queue up when several arrive at once | `sql.lock(db, "name id")`. Take the lock first and then read. It's released on commit or rollback |
| Add only if it's not there | `sql.add(db, table, {...}, {...})`, which returns how many rows were really added |
| Add if it's not there, update if it is | `sql.put(db, table, {...}, set=["column"], plus=["column to add up"])` |
| A long integer primary key that numbers itself | `Column("id", sql.BigId, primary_key=True)` |

- After `sql.add` raises an error, call `db.rollback()`. Don't catch it and then commit. On MySQL and MariaDB, the row that didn't fit has by then already been written into this transaction, cut short.
- It's best to take only one lock per transaction. Locks on MySQL and MariaDB are split into 4,096 slots, and different names occasionally land in the same one. Transactions that take two locks may wait for each other. The database then makes one of them fail, and running it again is enough.

For everything else, follow these rules and it works on all four:

- A text column used as a primary key, unique column or index needs a length, such as `String(200)`. It can't be `Text`. `Text` and `LargeBinary` can be any length, and the framework picks a large enough type when creating the table.
- Don't give a `Text` column a `server_default`. If you add one later, make it nullable.
- Storing time as an integer of milliseconds is the least trouble. With `DateTime(timezone=True)`, convert to UTC before writing. Except on PostgreSQL, what you read has no time zone, so treat it as UTC.
- For a table whose contents shouldn't be backed up, write `Table(..., comment="不进备份")` when declaring it. This works the same on every database, and the backup plugin then backs up only its structure. PostgreSQL needs version 0.2.12 or later of the backup plugin. Earlier versions back up the contents anyway.
- PostgreSQL `UNLOGGED` tables are emptied after the database ends abnormally, for example in a power failure. Use them only for temporary data that's fine to lose, such as today's counts. Don't use them just to keep something out of backups.
- To sort empty values last, write `order_by(column.is_(None), column.desc())`, not `nulls_last()`.
- Don't use `RETURNING`. For something that can be taken only once, select it first, then delete it and check that `rowcount` is 1.
- When deleting from or updating a table, a subquery in the condition can't read the same table directly, and can't have a `LIMIT`. Select the IDs first.
- With parent and child foreign keys, delete the children first.
- In handwritten SQL, the three kinds of quotes around columns named like keywords (such as `key` and `rows`) differ. Use SQLAlchemy table objects.
- You may detect and use something only one database offers, such as full-text indexes, but the feature has to work without it too, just more slowly.

**MySQL and MariaDB can't undo changes to table structure**. If an upgrade step fails halfway, what it already changed stays in the database. So always back up before upgrading. Steps have to be safe to run again from the start: look whether the column or index is already there before you touch it.

For a site on MySQL or MariaDB, create the database with `CHARACTER SET utf8mb4 COLLATE utf8mb4_bin`, so that it tells upper and lower case apart and can store emoji. If it's wrong, it's an error at startup.

### Easy to roll back, nothing left behind (draft)

- A version only adds and never removes. Leave at least one version before dropping or renaming a column, so you can always go back to the previous version.
- A plugin that stores other plugins' IDs has to delete its own rows when it receives a cleanup event, and have a test for it: when the other side's row is gone, its own page doesn't fail.
