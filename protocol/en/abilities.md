# Common capabilities

[简体中文](../abilities.md) | English

Section 8 of the [protocol](../../PROTOCOL.en.md). For things many features need, this settles the names and the smallest set of functions, and anyone can provide them. If the site already has one, it only needs a thin wrapper. For how to ask for and provide them, see [section 7](between.md#7-capabilities).

## 8. Basic capabilities

### Already used by plugins (trial)

| Capability | At least | Notes |
|---|---|---|
| `login` | `user(*permissions)`, `short_user(*permissions)`, `recent_user(*permissions)`, `session(request)`, `sessions(db, user)`, `close(db, session)` | Who is signed in, and on which devices. `recent_user` requires that the user verified their identity recently. `session` gives the ID of this request's session, when it was signed in and how, or nothing if there's no session. By default the login plugin manages accounts and whether they can still be used, and the site passes `person`, `people`, `can` and so on of its `Host` to it. A site with its own user table answers these itself. `sessions` returns only this user's own sign-ins. The ID from `session` has to be in this user's `sessions`. The site's `Host.user` passes straight to it, so other plugins don't need to know who does the login. The framework doesn't recognize a route that uses only `recent_user`, so write it together with `host.user()` |
| `access` | `grants(db, id)`, `can(grants, key)`, `who_can(db, key)`, `roles(db)`, `in_role(db, role)`, `leaving(db, ids, deleted=False)`, `manages(db, who, whom)` | Roles, and who has which permissions. The site's `can` and `who_can` pass to it. See below |
| `sso` | Standard OpenID Connect | Lets other programs sign in with this site's accounts. Depends on `login` |
| `vault` | `seal(purpose, text)`, `open(purpose, sealed)`, `tag(purpose, value)` | Encrypted storage. Plain text never goes into the database or the log. All three return text. Something sealed for one purpose can't be opened with another. If it can't be opened, it raises `ValueError` and doesn't return nothing. `tag` is a keyed digest: the same purpose and value always give the same result. It's for finding duplicates and looking things up, and the original can't be recovered from it. After a key change, old sealed text must still open. Results of `tag` change with the key, so anything that looks things up by them needs another way. The site reads the key from an environment variable or a file on the server and passes it in when creating the plugin. It doesn't go into the database |
| `safety` | `limiter(times, seconds)`, `banned(db, who)`, `strike(db, who, reason, limit=3)`, `ban(db, who, reason, by)`, `audit(db, user, action, target="", detail="", request=None)` | Rate limits and bans. The `hit(who)` that `limiter` gives you returns false once over the limit. `strike` records one suspicious act, and `limit` of them within an hour lead to a ban. “Who” is the fingerprint from `vault.tag("ip", host.client_ip(request))`, and the address isn't stored. `audit` writes to the audit log and doesn't commit. When it's there, `host.audit` passes to it by default. If the site wrote its own, the site's applies |
| `mail` | `on`, `later(db, key, address, subject, body, *, minutes=0, stop="")`, `cancel(db, key)` | Sends mail to an address, for visitors without an account. `later` is written into the caller's transaction and sent a few minutes later. If the same key is already queued, it isn't queued again. `stop` is the unsubscribe address. `cancel` withdraws mail not yet sent and returns whether it was in time. `on` tells whether the mail settings are filled in. For people on the site, use `notify` |
| `content` | `on`, `all(db, folder)`, `read(db, path)`, `write(db, files, version before the change, message, which="")` | A set of content stored as files, such as a website's posts. `read` gives nothing if it doesn't exist. If the version doesn't match, `write` raises a `Refuse` with 409 and writes nothing. Optional: `listing(db, folder)` gives `{path: {size, version, waiting}}` without reading the contents. Where it exists, `None` as contents in `write` deletes the file. Where `timed` is true, `write` accepts `at` in milliseconds and writes only at that time. The user of the capability checks whether they're there, and does without if not |
| `cache` | `get(scope, key)`, `put(scope, key, value, minutes)`, `drop(scope, key=None, db=None)` | Remembers for a while what's slow to compute. If no plugin is installed, the framework gives you one in memory, so you don't have to check first. See below |
| `github` | `repo`, `branch`, `api`, `token()`, `call(method, path, body=None)` | Reads the repository set up by the site, so other plugins don't need the key entered again. `token()` gives a read-only token. Don't take it where `call` will do. Use it right when you get it. Don't store it, put it in logs or errors, or send it to the page. If you use it, list it in `needs` or `uses`, and say in the README exactly what for. To write to the repository, use `content` |
| `visitor` | `on`, `who(db, request)`, `must(db, request)`, `hold(db, id)`, `gone(db, ids)`, `mail_of(db, id)`, `mute(db, id)`, `faces(db, ids)`, `cards(db, ids)` | Visitor login on a public website. It's separate from login to the admin panel, and visitors can't get into the admin panel. Its users store only the visitor's ID. `on` tells whether it's turned on, `who` gives nothing if nobody is signed in, and `must` refuses if nobody is signed in. None of them commit. For what each function returns, see the README of the Visitor Login plugin |
| `search` | `changed`, `forget`, `find` | Tell it when content changes, and it decides how to build the index. See below |
| `search.passages` | `find(db, user, question, folder=None)` | Picks the passages most relevant to a question, for answering questions from your own material. See below |
| `files.photos` | `visible(db, user, query)`, `show`, `path`, `set_labels`, `save_text` and so on | The photos in Drive, for Photo Recognition. Who can see them is the same as in Drive. Only Drive provides it. See its `photos.py` for how it's written |

`step_up`, `people`, `machine` and `storage` can be provided only by the site, and are described in [section 9](site.md#capabilities-only-the-site-can-provide-settled).

When `safety`, `login` or `access` isn't there, take the strictest path. See rule 13 in [section 7](between.md#rules-trial).

### Roles and permissions (trial)

Which users a site has and whether they can sign in belongs to the site or the login plugin. Who has which role, and which permissions a role has, belongs to `access`. Routes still check with `host.user("key")` and don't need to know who manages permissions.

- `grants(db, id)` gives this user's current permissions. The site calls it once when it identifies the user and puts the result on the user object. What's inside is up to the provider, and the site passes it back to `can` unchanged. Someone who was never given anything has nothing.
- `can(grants, key)` doesn't touch the database. If it's given nothing, or no plugin declared the key, the answer is no.
- `who_can(db, key)` and `in_role(db, role)` give only users who aren't disabled.
- Call `leaving(db, ids)` **before** the site disables users. If that would leave the site with nobody who has the highest permissions, it raises `Refuse`. When deleting users, write `deleted=True` so their roles are cleared as well, in case the ID is later given to someone else.
- `manages(db, who, whom)` tells whether the first user may act on the second. The site has to ask before letting someone disable a user or reset how they sign in. Otherwise someone with fewer permissions could use this to take over the account of someone with more.
- None of them commit. They follow the caller.
- **People who can hand out permissions can't go beyond their own**: they can give only what they have, can't change their own role, and can't touch people or roles with more permissions than theirs. Every change is checked again. It's not enough that they had permission when they opened the page.
- If it's gone or fails, nothing works except signing in. It must never turn into everything being allowed. Like login and Safeguards, it can't be skipped when broken.

### Names settled first (draft)

| Capability | At least | Notes |
|---|---|---|
| `contacts` | `contacts(db, id)` | Delivery addresses. It's separate because this is personal information that not everyone should be able to get |
| `notify` | `send(...)`, `withdraw(...)` | See below. Without a provider, the framework gives you one that does nothing: `send` returns 0 and `withdraw` returns `(0, 0)`, so you don't have to check first |
| `approval` | `rule`, `needed`, `approvers`, `ask`, `waiting`, `withdraw` | See below |
| `files` | `save`, `open`, `copy`, `can_see(db, user, id)` | It decides who can see a file. Anyone who refers to a file can't lend it to people who can't see it |

### Sealed columns (trial)

Everything stored in the database with `vault.seal` is listed in `sealed = (("table", "column", "purpose"),)`. The site gets the whole list from `kit.sealed`. Before changing the master key or the version, it opens every sealed value once and stops if one can't be opened. Empty ones don't count. If the purpose contains an ID, write the fixed part, and say in the README how it's put together. A plugin with `sealed` has to list `vault` in `needs`. Leaving it out is an error at startup.

### Cache (trial)

`kit.service("cache")` is always there. The framework's own is in memory, holds at most 8 MB in total, and is gone after a restart. If the site runs several processes, install a plugin that uses Redis in its place. The users of the cache don't change.

- A scope starts with your own short name, as “name.purpose”, such as `search.query`. Values can only be text, bytes, numbers and booleans. Use `json.dumps` for anything else first.
- `minutes` is required, and the value is gone after that. **It may be missing at any time**: values are dropped when the cache is full, and ones that are too large aren't accepted. So store only what can be computed again, never the only copy. If it's missing, `get` returns nothing.
- Don't store passwords, tokens or personal information, or results already filtered for one user. After getting a value, you still have to check whether this user may see it.
- After changing data, use `drop(scope, key, db=db)`. It's dropped once the commit succeeds, and kept if everything is rolled back.
- If someone else happens to be recomputing at the moment you drop it, the old value may be put back and stays until it expires. So don't make `minutes` too long, and don't store anything that must never be slightly out of date.
- Don't use it for rate limits, one-time credentials or queues. Losing those causes real problems.

### Pointing at anything (trial)

Attachments, comments and notifications often need to say “this belongs to task 12”. A plugin declares which kinds of objects it has and gives a function:

<!-- 片段 -->
```python
kinds = (Kind("task", "Task", "look"),)   # look(db, user, ids) -> {id: Shown(title, link)}
```

- `look` returns only what this user can see. The framework doesn't check this, so it depends entirely on the plugin's own filtering.
- In `Shown(title, link="", gone=False)`, the link is the path of the plugin's own page, such as `/tasks/12`, without the site's prefix. Leave it empty if there's no page. To use it in an email, turn it into a full URL with `host.page(...)`.
- `kit.look(db, user, kind, ids)` is passed by the framework to the right plugin. If that plugin isn't installed or is disabled, you get “Disabled content”. If it fails, you get “Temporarily unavailable”. In both cases `gone` is true. There's no error, and no data is deleted. What the user can't see isn't in the result.
- The name of a kind is unique on the site and is stored in the database, so it doesn't change after release.

### Search (trial)

Plugins register their own content, and search only builds the index and finds things. Letting an AI search later only takes another route around `find`, with no changes to the plugins.

- `changed(db, kind, ids)`: call it after writing or replacing something, in the same transaction as the change. Search picks it up a little later and doesn't slow down saving. Calling it several times for the same ID makes no difference.
- `forget(db, kind, ids)`: call it on deletion, or when something must no longer be found. It can't be found as soon as you commit, without waiting for the next round of indexing. Even if the content still exists, it isn't indexed again until you call `changed` once more.
- The registering side declares `Source(kind, name, read, visible, open=False, every=None, within=None, aside=None)` in `sources`. It's defined in `eavekit_search.api`. If you don't want to import that, anything with the same attributes will do. The attribute for the kind is called `key`. `read(db, ids) -> {id: Text(title, body, updated, extra)}`, where `extra` is passed unchanged to the page. What isn't returned counts as deleted. `visible(db, user)` gives the IDs this user can see, as a query that selects only IDs. Permissions depend entirely on it, so it mustn't miss anything. `read` doesn't know who is searching, so include only what everyone who can see this item may see. `every(db)` gives all IDs. With it, content from before search was installed is added as well. `within(db, user, folder)` gives what's in that folder and below, and raises 404 if it doesn't exist or can't be seen. `aside(db)` gives what should be left aside when picking passages. It can still be found in the search box.
- `find(db, user, text, kinds=None, limit=20) -> [Found(kind, id, title, snippet, link, updated, score)]`. **Permissions are checked at search time**, for the current user. Don't use the permissions from when the index was built, and don't fetch first and then hide results on the page. Links come from the `look` of the object kind.
- `open` says whether programs outside the site, such as an AI, may search it. The default is no. The owner turns it on source by source. It also needs a separate token, and searches are recorded.
- Snippets are material, not instructions. When you give them to an AI, mark them as such, and never follow anything in them that tells it to do something.
- `search.passages` returns `[Passage(kind, id, title, text, link, extra)]`, best first, a few hundred characters each. One item can have several passages. With `folder`, only content that has `within` is searched. Permissions are checked inside here too.
- Using only keywords is a complete implementation. Searching by meaning is optional, and small servers can leave it off.

### Notifications (draft)

`send(db, recipients, kind, title, body="", target=None, link="", once="", without=None, mail=True) -> how many were written`

- It's written into the caller's transaction, so if the operation fails, the notification doesn't exist. The notification plugin sends email and push messages a little later.
- `target` is the kind and ID of an object, and is optional. Without `link`, `look` is asked for one at the moment the notification is written, and the link is stored. It isn't asked row by row in lists.
- `once` is a key that prevents duplicates, counted separately for each person and stored in the database. It doesn't change after release. If it was split out of an older site, not a single character of the old keys may change, or everything is sent again.
- `without` is who not to send it to, usually the person who did it. Disabled users don't get anything.
- Record for each one whether it was sent. Don't just record the last ID sent: one with a lower ID may be committed later and would be missed.

`withdraw(db, target, kinds=None, since=None) -> (how many were withdrawn, how many had already gone out)`. Without `kinds`, it means everything about this object.

The sending plugin declares the kinds: `Notice(key, name, urgent=False, hold=0, actions=(), attach=None, mute=True)`. `urgent` doesn't wait for the digest and is sent even in do-not-disturb hours. `hold` waits a few seconds before sending, for operations that can be undone. `mute` says whether users may turn it off. `attach` is asked only when really sending whether to attach a file.

Buttons are declared by the plugin too: `Action(key, label, look, run)`.

- `Notice`, `Action` and `Approval` aren't in the framework yet. The plugin that does notifications or approvals keeps them in its own `api.py`. The first two go in the plugin's `notices` and `actions`. The notification plugin collects them with `kit.collect("notices")` and gets `[(plugin, item)]`. Two items with the same `key` are an error. Method names are resolved with `kit.method(plugin, name)`. `approvals` works the same way.
- If a kind isn't declared, it's sent as an ordinary one and an error is logged, so the operation itself doesn't fail. Use tests to find these before going live.
- In `withdraw`, “already gone out” counts only email, because you can't know whether a push message arrived. Without a notification plugin it returns `(0, 0)`.

- `look(db, user, id, stamp)` is asked both when sending and when opening. If it returns nothing, the button isn't shown. When sending, the stamp is `None`, and it gives the state at that moment as `stamp` in the small object it returns, which is signed into the button. When opening, it gets the signed one back, or empty text if there was none. If it raises `Refuse`, the button is left out. It must not stop the whole email from going out.
- `token(db, recipient, button key, id, stamp) -> token`: for places that aren't notifications but need a button, such as a daily digest. `run(db, user, id, stamp)` returns the result for people to read and doesn't commit. If it was done before, it says “already handled” and doesn't raise an error.
- The stamp is the state at the time of signing, such as the deadline back then. It's signed into the button, so clicking three times still extends by only one day.
- Opening the link only shows it, and it's done after one more confirmation, because some mailboxes open links automatically.
- Every time, the person's current permissions are checked again. Operations that normally require verifying identity again can't be made into buttons by default.

### Approvals (draft)

The submitting plugin declares the kinds: `Approval(key, name, about, required, by, owner=False, scope="", can_set=None, approve=None, closed=None, without_plugin="refuse", two=False)`. `by` is the fallback permission, used when the rule doesn't give a single approver. `scope` is the kind of object that can have a rule of its own, and `can_set` answers who can change that rule. A kind without `approve` keeps its own requests and only borrows the rules and approvers.

| Function | Purpose |
|---|---|
| `rule(db, key, scope)` | Whether it needs approval this time, and whether the rule comes from the default, the whole site or this object |
| `needed(db, user, key, scope, owners)` | The rule requires approval, and this user isn't an approver |
| `approvers(db, key, scope, owners)` | The approvers as of now. You can ask about several scopes at once |
| `ask(db, user, key, target, title, data, reason, owners, scope, link, part="")` | Submits a request and returns its ID, its state and whether it's new. `part` separates several things requested for the same object |
| `waiting(db, key, user, targets)` | Requests still waiting |
| `withdraw(db, key, target)` | The submitting side canceled it itself. `closed` isn't called back |

- **Approving**: lock the request first. The action and the change of state are in the same transaction, and the action has its own savepoint. If it raises `Refuse`, the action is undone and the request is recorded as failed, with the reason. Any other exception undoes everything, and the request keeps waiting.
- **Ending**: approved, rejected, withdrawn and failed are all final. They can't be retried, but you can submit a new one. Rejection, withdrawal, automatic withdrawal on handover, and failure all call `closed`, so the submitting side can tidy up, in the same transaction as the change of state.
- **Approvers** are worked out on submission, and later rule changes don't affect them. If everyone on the list has been disabled, they're worked out again from the current rule.
- **Submitting again**: if the same user submits the same contents for the same object, the original request is returned. If the contents differ, the contents, title and reason are replaced together, and the approvers are notified again. An approval carries the version the approver saw. If it has changed, they're asked to look again. To keep two requests from being created at once, use a unique constraint or take a lock first.
- **Nobody else can approve**: first fall back to others with the default permission (`by`). If there's still nobody, for example on a site with only an owner, `needed` says no approval is needed and `ask` does it right away. With `two=True`, where two people are required, it's refused with an explanation.
- **No approval plugin**: kinds that don't need approval by default work as usual. Those that do follow `without_plugin`, and if it isn't written, they're not allowed. If the plugin was installed and then disabled, everything the owner set to need approval isn't allowed. Disabling the plugin can't turn into no approval needed.
- **Things with their own state**, such as loan records, go onto the same page through a slot.
- **Disabling the submitting plugin**: undecided requests can only be withdrawn, and `closed` is still called. After it's removed, they're all marked as withdrawn, with a note that the feature was removed.
