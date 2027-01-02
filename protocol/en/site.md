# The site

[简体中文](../site.md) | English

Section 9 of the [protocol](../../PROTOCOL.en.md): what the site gives the framework, and what it gets back. For a step-by-step tutorial, see [Connect a site](../../docs/en/connect-a-site.md).

## 9. What the site provides

The site inherits from `Host`, hands the plugins to `Kit`, and then connects `Kit` to its own website.

### Required (settled)

| Function | Purpose |
|---|---|
| `engine()` | The database, wrapped in `fit(...)` when created. Plugins don't open connections of their own, so this is where the site controls how many are used in total |
| `session()` | A session for use outside routes, which works as `with host.session() as db:` |
| `db()` | The session for routes, returned as `Depends(...)`. Don't wrap the whole request in one big transaction, and don't commit for the plugin |
| `user(*permissions)` | The user who is signed in, returned as `Depends(...)`. 401 if nobody is. If several permissions are given, all are needed, or it's 403. The object has an `id`, an integer that never changes |
| `can(user, permission)` | Whether the user has a permission. It's called many times in one request, so don't touch the database in it |

`db()` and `user()` have to use the same function to get a session. Otherwise one request takes two connections.

### Optional, with defaults (settled)

| Function | Purpose | If you don't write it |
|---|---|---|
| `setting(key, default)` | The current value of a setting. See below | Always the default |
| `short_user(*permissions)` | Same as `user`, but gives the database connection back right after checking. For long polling | Same as `user` |
| `background()` | The session for background threads and scheduled tasks | Same as `session` |
| `client_ip(request)` | Which address the request comes from. Behind a reverse proxy you have to rewrite it, and it has to resist forgery | The address that connected directly |
| `audit(db, user, action, target="", detail="", request=None)` | Writes to the audit log and doesn't commit | Recorded by the `safety` capability if installed, otherwise not recorded |
| `notify(db, recipients, kind, title, body="", link="")` | The site's own notifications. Doesn't commit. It's separate from the `notify` capability and isn't passed on to it. New plugins use the capability | Does nothing |
| `release(db)` | Gives the connection back before waiting for something outside. If there are uncommitted writes, it neither commits nor gives it back and only logs a warning, so call `db.commit()` first | Already written. Usually left as it is |

These are on trial:

| Function | Purpose | If you don't write it |
|---|---|---|
| `everyone(db, search="", skip=0, limit=50)` | One page of users as a series of `Person`, including disabled ones, in a fixed order. For pages where you pick people, such as assigning permissions | Empty, and the caller falls back to entering IDs |
| `now()` | The current time in the site's time zone, with the zone. Daily tasks go by it | The server's time zone |
| `page("/tasks/3")` | The full URL of a page. The site adds the prefix. If the site's URL isn't set yet, it gives empty text and the caller leaves out links and buttons | Empty text |
| `api("/notes/3")` | The full URL of a plugin's route. The site adds the prefix | An error, so write it if it's used |
| `acting(person)` | Changes made inside `with host.acting(person):` are recorded under their name | Does nothing |

### Capabilities only the site can provide (settled)

List the ones you have in `capabilities`, such as `capabilities = frozenset({"people", "step_up"})`. If you list one, you have to implement it. The framework doesn't try it at startup.

| Capability | Functions | Agreement |
|---|---|---|
| `machine` | `machine()` | Returns `Depends(...)`, which gives a `check(name)` that raises `HTTPException` if the caller isn't a registered node. `check` is an ordinary function, not `async` |
| `step_up` | `step_up(db, request, user, action)` | Lets the user through if they verified their identity recently, and otherwise raises an exception that makes the front end ask for it. It can't say no by returning false |
| `people` | `people(db, ids)`, `who_can(db, permission)`, `person(db, id)` | In order: `{id: Person(id, name, active)}`; the IDs of users who have the permission and aren't disabled; the same kind of user that `user()` gives, or nothing if they're disabled or don't exist |
| `storage` | `data_dir(plugin name)` | A folder just for this plugin that already exists and can be written to |

### Several users with different permissions (trial)

The framework assumes several people use the site at the same time. It doesn't assume the owner is the only one, or that anyone has a particular ID.

- **Who can do what belongs to the site**: the framework asks only `can` and `who_can` and ignores roles. The site can write these itself or hand them to a plugin that provides the `access` capability. See [section 8](abilities.md#roles-and-permissions-trial).
- **Read once when identifying the user**: on every request, `user()` reads the user's current permissions from the database and puts them on the object it returns, and `can` looks only at that object. Nothing is remembered between requests, so a permission that's taken away is gone on the next request. The user from `person()` has to carry permissions in the same way.
- **Not stated means no**: not assigned, can't be read, or a key nobody declared all make `can` return false. If reading the database fails, let the request fail.
- **They have to agree**: `user(permission)`, `can`, `who_can` and the front end's `can` use the same source.
- For a site with a single user, `can` can just return true. Nothing else needs to be installed.

### Languages (trial)

- `languages` lists which languages are on, and the first is the default, such as `("zh-CN", "en")`. Without it there's only Chinese, and English isn't shown even if a plugin has it.
- **Each request is handled separately**: routes in `kit.router()` read the `Accept-Language` request header and choose among the languages that are on: first an exact match, then the same language, and otherwise the default. If the site lets people choose a language, store the choice with the user and have the front end send this header with every request.
- For permission pages, settings pages and plugin managers the site writes itself: `i18n.local(kit.permissions)`, `i18n.local(kit.settings)` and `i18n.about(plugin)`. For the reason something didn't start, use `i18n.local(kit.broken[name].why)`. If these routes aren't in `kit.router()`, first call `i18n.use(i18n.pick(request header, languages))`.
- **Notifications are sent in the recipient's language**, whoever caused them. The site writes `languages_of(db, ids)`. Without it, everyone gets the default.

### Settings (settled)

- `setting(key, default)` reads from memory and doesn't touch the database. If nothing was saved, it returns the default. Plugins write `host.setting("key")`, and the framework passes in the declared default.
- If the site gives text and the default isn't text, the framework converts it to the type of the default. A switch understands `true 1 on yes` and `false 0 off no`, and the Chinese words for yes and no. Empty counts as off. An empty number uses the default, and a whole number doesn't accept decimals.
- If a value can't be understood or is out of range, a switch always counts as off and anything else uses the default. Each is logged once as a warning. So **name switches so that off is the stricter side**: “allow posting without review”, not “review before posting”. Then a broken value never loosens anything.
- **The site must not refuse to start because a value in the database isn't valid**. Otherwise you can't get into the admin panel, and so can't fix it. Only mistakes in the configuration file stop it from starting.

### Saving settings (trial)

Before saving, a settings page calls `kit.clean_setting(key, value)`, which returns (the value to store, whether identity has to be verified first). If the value isn't valid, it raises `Refuse`. What's returned already has the declared type. You can also store it as text, and it's converted back when read.

`Setting` also accepts:

| Write | Meaning |
|---|---|
| `unit`, `group` | The unit, and the group it's suggested to be shown in. For display only |
| `choices` | Only these values can be chosen, written as a tuple of values |
| `labels` | How the values in `choices` are shown, as `{value: name}`. Those not listed show the value itself. What's stored and submitted is always the value, not the name |
| `least`, `most` | The range of a number |
| `many=True` | Several items separated by commas. The plugin reads a list, and it's still stored as text |
| `careful` | Which new values require verifying identity again. `True` means any change does |
| `secret=True` | Secret. The default can only be empty text. If the site has no `vault` capability, it's an error at startup |

**The site seals secret settings**: `clean_setting` returns plain text. The site seals it with `vault.seal` before storing it, opens it with `vault.open` when reading it into memory, and `setting()` gives the plugin plain text. Pages, routes, logs and errors say only whether it's filled in.

### Lists you get from the framework (settled)

- `kit.permissions` and `kit.settings` cover everything installed, including disabled plugins. The site builds its permissions page and settings page from them. To leave out disabled plugins, filter with `kit.live()`.
- `app.include_router(kit.router(), prefix=...)` connects all routes. After that you can read `kit.public_routes`, `kit.polls` and `kit.large_bodies`. None of the paths include the prefix added by the site. For `polls`, successful requests can be sampled or left out of the log. Failed ones must be logged, and they don't count as slow requests.
- `kit.public_routes` is every public route and its reason. Read through it once everything is connected.

### A look at the database (trial)

`kit.database()` tells you at once which kind of database it is, how large it is, which plugin each table belongs to and how large the table is, which upgrade steps each plugin has done and which are left, and how many connections there are now and at most. It only reads, the everyday account is enough, and it's meant for admin pages and alerts. Don't call it on every request.

- Row counts are the database's own estimates. On SQLite they're really counted. A table with an empty `plugin` doesn't belong to any installed plugin. It may be the site's own, or left by an earlier plugin. The framework doesn't judge whether it can be deleted.
- `tight` is true when 80% or more of the connections are in use.
- On the web page you can only look: it doesn't run SQL given by anyone, drop tables, change the database address or upgrade table structure. All of these are done with commands on the server.

### Opening and closing (settled)

<!-- 片段 -->
```python
kit = Kit(Site(), [Login(), Notes()])
app.include_router(kit.router(), prefix="/api")

kit.prepare()   # Or upgrade from the command line and call only kit.check() here
kit.start()
...             # Once a minute, call kit.tick() or kit.run_tasks(db)
kit.stop()
```

- You always have to call either `kit.prepare()` or `kit.check()`. `kit.start()` doesn't check by itself.
- If one plugin fails to start, those already started are stopped in reverse order and the whole site doesn't start. To skip it instead, see [section 11](package.md#broken-plugins-trial).
- `kit.stop()` waits at most 30 seconds. If your container gives you only 10 seconds, write `kit.stop(patience=8)`.

### Scheduled tasks, one after another (settled)

The site calls `kit.run_tasks(db)` once a minute, which runs the tasks one by one with this session in the calling thread. Tasks commit by themselves and must be safe to run again. If one fails, the framework rolls it back, logs it and goes on to the next. Put the site's own steps before it.

### Scheduled tasks, independent of each other (trial)

- Call `kit.tick()` instead. Each task has its own thread and session. If the last run hasn't finished, this one is skipped. Use either this or `run_tasks`.
- At most `kit.task_threads` run at once, 2 by default, so they don't use up the database connections. If both get stuck, the others have to wait.
- `kit.wake(name)` runs one right away. Call it after committing. `kit.task_states` tells when each task last ran, how long it took and whether it failed. A restart clears it.
- Within a round, `Task(last=True)` comes last, for tasks that send things.

### Once a day (trial)

- `Task(name, function, at="08:00")` goes by the site's `Host.now()`. The last day done is recorded in the `plugin_tasks` table, so a restart doesn't run it again.
- If it was missed because the service was down or the plugin disabled, it's made up once on the same day, but not on later days.
- If it fails, it's tried again after 10 minutes on the same day, at most 3 more times, so 4 in all. Retries are kept in memory, so there are none after a restart.
- If today's time has already passed when it's first installed, it starts tomorrow.

### Entry points without login (trial)

When someone clicks a signed button in an email, the plugin has only an ID. `person(db, id)` turns it into the same kind of user that `user()` gives, or nothing if they're disabled. Changes made inside `with host.acting(person):` are recorded under their name.

Sign with `tag(purpose, contents)` of `vault`. Plugins don't get a key of their own. The purpose starts with the plugin's name. The contents have to include the recipient, the action, the object and the expiry time. Check it with a constant-time comparison.

### Command line (trial)

A plugin writes `commands = (Command(action, description, function, function that adds arguments),)`, and the site attaches them with `kit.add_commands(subcommands)`, to be called as “plugin action”. The function receives `args`. Returning nothing or 0 means success.

### Turning plugins on and off at any time (trial)

If your site needs this, use `LiveKit` from Plugin Manager. See [section 14](package.md#turning-on-and-off-trial). To write your own, inherit from `Kit` and change these two:

| Function | Purpose |
|---|---|
| `live()` | The plugins that are on now. Slots, events, scheduled tasks, object kinds and the command line look only at these |
| `gives(capability)` | Whether this capability is there now. If the plugin that provides it is off, it isn't. To find out who provides it, ask `kit.owner(capability)` |

**Changing only these two isn't enough. The following belong to the site**:

- The framework doesn't block the routes of disabled plugins. The site has to answer 503 itself.
- At the moment of switching, the site calls the plugin's `start` or `stop` itself.
- A plugin that others need can't be turned off.

### To be added (draft)

- `Config(key, description, required)`: things written in the configuration file, such as private keys and lists of names. Changes need a restart, and they're never shown on a page. If a required one is missing, the plugin isn't enabled, the log says why, and everything else works as usual.
- `for_` on `Permission`, which suggests whether it's for managers or ordinary members, and `split_from`, which says which older permission it was split from. The site decides which role gets it.
- Plugins say whether their own folder needs to be backed up, and the site's backup reads that list.
- `roles(db)` and `in_role(db, role)` on `people`, which return nothing on a site without roles. They aren't on `Host` yet, so plugins shouldn't call them. The `access` capability already has them.
