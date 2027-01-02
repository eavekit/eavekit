# Between plugins

[简体中文](../between.md) | English

Sections 6 and 7 of the [protocol](../../PROTOCOL.en.md). Plugins don't import each other's code. When they need to work together, they use the following. Longer examples are in the [cookbook](../../docs/cookbook.md) (Chinese).

| I want to | Use | If the other side isn't installed |
|---|---|---|
| Let others put things on my page | Slots, `kit.slot` and `kit.ask` | That entry isn't there |
| Tell others about something that must succeed together with my change | Event, `kit.emit` | Nobody listens, which isn't an error |
| Have others do something after my commit succeeds | Event, `kit.after` | Nobody listens, which isn't an error |
| Ask someone to do something for me | Capability, `kit.service` | It's `None`, and you decide what to do |
| Point at someone else's object | Object kind, `kit.look`. See [section 8](abilities.md#pointing-at-anything-trial) | “Disabled content” |

## 6. Shared slots and events

When a lower layer doesn't know the layer above it, use these two to hand data back.

### Slots (settled)

- `kit.slot(name, args...)` asks every plugin that put something there and returns `[(plugin, result)]`. If one fails, it's only logged and the others aren't affected. If the first argument is a database session, whatever that plugin wrote is undone too.
- To tell “nothing there” from “couldn't get it”, use `kit.ask(db, name, args...)`. It returns `([(plugin, result)], [plugins that failed])`, and each plugin runs in its own savepoint. For example, when you collect problems and a plugin fails, you can't treat what it reported before as fixed, and you also have to say that its check didn't complete.
- Don't use slots for things that must all succeed, because a failure in a slot doesn't affect the others. Use events.

| Slot | Arguments | Returns |
|---|---|---|
| `approvals.pending` | `(db)` | What's waiting for approval |
| `approvals.mine` | `(db, user, limit)` | What I submitted that hasn't been decided |
| `approvals.history` | `(db, scope, state, limit)` | What has been decided |
| `project.tab` | `(db, project_id)` | The contents of one tab on a project page |
| `monitor.queue` | `(db)` | The length of the queue and the earliest time in it |
| `menu.badge` | `(db, user)` | The small number on a menu item, counting what this user can see. 0 if there's nothing |
| `monitor.checks` | `(db)` | Problems the plugin found in itself, as `{id: description}`, empty if there are none. IDs start with the plugin's name, stay the same for the same problem, and have at most 80 characters. The description is one sentence for people to read |

To collect `monitor.checks`, use `kit.ask`. The framework adds the plugins that didn't start, and you don't get those entries with `kit.slot`.

### Events that succeed together (settled)

`kit.emit(name, args...)` tells the plugins registered in `on`, in dependency order, in the same transaction as the sender. An error in any of them makes the whole thing fail. So use it only for what must succeed together, such as cleanup and handover. The listener doesn't commit.

| Event | Arguments | When |
|---|---|---|
| `file.text` | `(db, item, content)` | The name, tags or text may have changed |
| `file.replaced` | `(db, item)` | The contents were replaced |
| `file.derived` | `(db, item)` | The thumbnail and text are ready |
| `file.purged` | `(db, item)` | Just before it's deleted permanently |

**Cleanup events** have names ending in `.purged` or `.disabled`, and disabled plugins hear them too. So register them in `on`, not in `after`, because `after` isn't called while a plugin is disabled. A plugin that didn't start receives neither kind. If you store other plugins' IDs, also have a scheduled task check that they still exist.

### Events after the commit (trial)

These are sent only once the whole change has been committed, and are used for refreshing and for generating pages. Write `kit.after(db, name, args...)`. Listening plugins register in `after`.

The two kinds are written slightly differently, and it's easy to mix them up:

| | Succeed together | After the commit |
|---|---|---|
| Send | `kit.emit("notes.gone", db, id)`. The session is an argument you pass yourself | `kit.after(db, "notes.changed", id)`. The session comes first |
| Listen | `on = {"notes.gone": "clean"}` | `after = {"notes.changed": "refresh"}` |
| The listener receives | `(db, id)`, with the sender's session | `(db, id)`, with a new session that it commits itself |
| The listener fails | Everything is undone | It's only logged, and the next one runs |

- It's sent only if the commit really happens. If everything is rolled back, nothing is sent. What was registered inside a savepoint is dropped if the savepoint is rolled back, and otherwise follows the level outside.
- Arguments can only be numbers, text, booleans and nothing. To pass an object, pass its ID.
- Within one commit, the same event with the same arguments is handled only once.
- By default it doesn't slow down the current response. Listeners run in order in a separate thread, so each should take no more than a few seconds. Over 5 seconds, a warning is logged. For anything longer, just wake your own scheduled task here with `kit.wake(task name)`. With `wait=True` it's done at the moment of the commit before continuing, for cases where “taken down” has to mean it's really down.
- Who caused it (kept in context variables, as with `host.acting`) is carried along. It isn't carried to tasks woken by `kit.wake`. To record those under someone's name, store it yourself.
- If the process exits partway, what wasn't done is lost and isn't made up. If it mustn't be lost, record in your own table that it still has to be done, and let a scheduled task catch up.
- Afterwards, objects read earlier in the original session are out of date. Read them again to show the result.
- When the service shuts down, what's queued is finished first and the plugins are stopped after that, waiting at most 30 seconds.
- In tests, wait for them with `kit.settle()`, not with `sleep`.
- **Notifications don't use this**. They're written into the current transaction. See [section 8](abilities.md#notifications-draft).

### Names (settled)

- Shared names are those in the tables above. A wrong name is an error at startup or when it's used. Names used on only one site start with `site.` and aren't checked. Plugins meant to move to other sites shouldn't use them.
- Nobody putting anything in, or nobody listening, isn't an error.

### A plugin's own events (trial)

- They're called “plugin.action”, listed in `emits`, and sent only by that plugin. Document the arguments under “Dependencies” in the README.
- **An event is sent in only one of the two ways**. Say which in the README, and the listener registers it in `on` or `after` accordingly. On the wrong side it's never received. `eavekit.check` and the test site report this as an error, and a live site logs it the first time the event is sent.
- Other plugins listen in the usual way. If the name isn't in the sender's `emits`, it's an error at startup. If the sender isn't installed, nothing is heard. That isn't an error, and a line is logged at startup.

### To be added (draft)

- Split slots into two kinds. For those above, the collecting side filters. For summary slots, **the side that puts things in** filters by `user` and doesn't hand over what that user can't see:

| Summary slot | Used for |
|---|---|
| `home.cards` | A block on the home page |
| `todo.items` | My to-dos, with due dates, so they can be sorted together |
| `calendar.items` | What happens in a period of time |
| `find.items` | Unified search, with a limit per plugin |
| `digest.items` | A section of the daily digest |
| `recycle.items` | What was deleted and can still be restored |
| `person.holdings` | What's under someone's name, listed for people to check before a handover |

- A function that puts things into a slot doesn't commit and doesn't wait for anything outside.
- Each slot states which small object it returns. Don't return table objects, or things break as soon as the other side changes a field, and tests don't catch it. The framework checks the type and treats a wrong one as a failure. The settled slots will get their own small objects later.
- Handover uses the event `person.handover (db, from, to)`. If one plugin fails, everything is undone.
- A few more events: the cleanup events `folder.purged`, `project.purged` and `user.disabled`, and `project.hidden` and `project.restored` for soft deletion. After hearing “it's gone”, you may still hear “it's back”.

## 7. Capabilities

When a plugin needs someone else's feature, it says “what I need”, not “whom I need”. The provider can be the site or another plugin, so it can be replaced.

### Asking and providing (trial)

<!-- 片段 -->
```python
class Expenses(Plugin):
    needs = ("files",)               # It can't work without this. Missing is an error at startup
    uses = ("notify", "approval")    # Used if present. It runs without them too

class Drive(Plugin):
    provides = ("files",)

    def setup(self, kit):
        super().setup(kit)
        kit.provide("files", Files(self))
```

- Get it when you need it: `self.kit.service("files")`. It's `None` if there isn't one. Anything in `needs` is always there. The only exception is `notify`. Without a provider you get one that does nothing, so you don't have to check first.
- To find out whether there is one, use `kit.has("files")`. Those provided by the site count too.
- Before a feature has been made into a plugin, the site can stand in: `Kit(host, plugins, provide={"approval": object})`. Later, replace it with the plugin. Its users don't change.

### Four that only the site can provide (settled)

`machine` verifies nodes, `step_up` verifies identity again, `people` looks up users, and `storage` gives you a folder for files. Which ones a site has is written in `Host.capabilities`.

They're used directly as functions on `host`, not through `kit.service`, and a plugin can't provide them for the site. Plugins that use them still list them in `needs`. Otherwise, if the site doesn't have one, it only fails at the moment of the call. For how the functions are written, see [section 9](site.md#capabilities-only-the-site-can-provide-settled).

### Rules (trial)

1. **The side being called doesn't commit or roll back**. The route or scheduled task commits. To keep one failing step from affecting the rest, the caller opens a savepoint.
2. Route functions commit by themselves, so **never call a route function as an ordinary function**. If both a route and a capability need it, write a separate function that doesn't commit.
3. Use only these for arguments and return values: a database session, the current user, integers, text, booleans, and small objects with stated fields. Don't pass table objects. There's one exception: you may return **a query that selects only IDs**, such as “the projects this user can see”. The other side puts it into its own query and doesn't have to ask one by one.
4. Functions used in bulk take a batch of IDs or items at a time. For rules such as who can see what, offer both a check for a single item and a query.
5. When something can't be done for business reasons, raise `Refuse("a reason for people to read", status)`. The caller may catch it. If it reaches the route, the framework returns it to the front end with that status, so a checking function works in both places. Any other exception is a programming error. Don't catch it, and let everything be undone. `kit.emit` doesn't stop it. It's caught by whoever opened the outermost savepoint.
6. In a section that can be caught and continued, touch only the database. Don't write files, wait for other locks or connect to the outside, because those can't be undone. To connect to the outside, commit first and then use `kit.after` or a scheduled task.
7. Only add, never change. You may add optional parameters and fields, but not change what existing ones mean. To change something, use a new name and keep both for a while.
8. Plugins don't import each other's code, with one exception: an `api.py` that the other side publishes on purpose, containing only the definitions of small objects and their descriptions.
9. `needs` can't form a circle, which is an error at startup. `uses` can point both ways, because capabilities are fetched only when used. That's why you can't call other plugins' capabilities in `setup`. Data you need in the other direction goes through the slots of section 6.
10. If two providers offer the same capability, or both the site and a plugin do, it's an error at startup. So is declaring a capability and not handing it out. If nobody provides something in `uses`, a line is logged at startup, so a typo doesn't go unnoticed.
11. A plugin's own capability is called “plugin.capability”, such as `work.projects`. Those in section 8 use the short name directly.
12. When you need locks, lock the single object first and the list after that, and try to lock only one thing per transaction.
13. **If something guards access, losing it must make things stricter**. When review, rate limits, permissions and the like rely on someone else's capability and you get `None`, take the strictest path. It must never turn into letting everything through. This applies to `uses` too, where the user of the capability checks it themselves.
