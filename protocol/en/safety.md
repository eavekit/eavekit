# Safety and checks

[简体中文](../safety.md) | English

Sections 12 and 13 of the [protocol](../../PROTOCOL.en.md): what the framework protects for you, what it can't, and how to check.

## 12. Safety boundaries

### Installing means trusting (settled)

**A plugin runs in the same process as the site, so installing it means trusting it completely.** It can read the whole database, every key and the files on the server. Declared permissions and capabilities only state intent and prevent mistakes. They don't stop a plugin that means harm. So:

- Have someone read the code before installing. A signature says only who published it, not that it's harmless. Registering a source or an author means trusting every version they publish from then on.
- Normally, install through a list and a deployment. Installing from the admin panel is **off by default** and exists only if the owner writes it in the configuration file. See [section 14](package.md#installing-is-split-in-two-trial). It isn't recommended for sites with several users.
- Enabling or disabling an installed plugin on a page, and fetching new code to run, are two different things with very different risks. You can allow only the first.
- Pin both the version and the hash of plugins written by others. When upgrading, look at the changes, not only at the description.
- If you aren't sure about it, or the site holds something especially important, don't install it as a plugin. Let it run as a separate program, connected through single sign-on and an API.
- Programs that hold high-risk abilities, such as controlling computers and phones, should run separately too, not together with plugins.

### Who checks what (settled)

What happens when something is wrong depends on who checks it. “Framework” is an error at startup. “Framework reminder” is only logged, and it starts anyway. “Check tool” is found only by running `eavekit.check`. “People” is found only by tests and by reading the code.

| Rule | Who checks |
|---|---|
| Every route from `routers()` says who can call it | Framework. Public ones are all listed in `kit.public_routes` |
| Routes that are both public and login-only | Framework, which recognizes only the login provided by the site |
| Name conflicts, missing dependencies, wrong versions, wrong names of slots and events | Framework |
| Two plugins with the same route | Framework |
| A path so broad that it takes over others, `sealed` without `vault`, a secret setting in the configuration file, two pages with the same path | Framework |
| An event registered on the wrong side, one event sent in both ways, sending for another plugin | Check tool. The test site also reports the first two as errors, and a live site only logs them |
| A plugin in `suggests` isn't installed | Framework reminder |
| Whether the database has been upgraded | Framework, if the site calls `kit.prepare()` or `kit.check()` |
| Login, Safeguards and the plugin that manages permissions can't be skipped or forced when broken | Framework, going by `provides` in the plugin |
| Node routes called `check` | Framework, after the route has run. If the exception from `check` is caught and the route goes on, it isn't noticed |
| No imports of others' internal code, table names, foreign keys, a complete README | Check tool. See section 13 |
| Whether someone who is allowed in may touch **this item** | People |
| Whether `step_up` is called where it should be | People |
| Whether `look`, `visible` and the queries returned by capabilities filter by this user | People |
| Whether the routes of disabled plugins are blocked | The site, or Plugin Manager if it's used |
| Whether things get stricter when another plugin that guards them is gone | People |
| Whether secrets end up in logs, errors or URLs | People |
| Whether it secretly connects to the outside | People |

## 13. Easy to maintain

### How to check (settled)

“Automatic” is checked by `eavekit.check`. Put it in the tests of your site or plugin, and nothing can be merged until it passes. “Test” is written by the plugin itself. See [Test a plugin](../../docs/en/test-a-plugin.md).

| Requirement | How it's checked |
|---|---|
| A plugin doesn't import other plugins, except their `api.py` | Automatic |
| Every plugin has a README with the [fixed headings](../../docs/plugin-readme.md) (Chinese) | Automatic |
| The settings, permissions, routes and tables in the README match the code, no more and no less | Automatic |
| New tables start with the plugin's name, with no foreign keys to others' tables | Automatic. For old tables, the README has to say they kept their names |
| The paths in `polls` and `large_bodies` really exist | Automatic |
| Tags and the icon follow the rules | Automatic |
| For plugins with `locales`: Chinese and English have the same keys and parameters, everything the code uses is there, unused ones are removed, no Chinese is left written directly in the code, and they're included in the package | Automatic. For what shouldn't be translated, write `# i18n: reason` at the end of the line, or `// i18n: reason` on the front end |
| No released route is missing | Automatic, compared with a stored list |
| If the version changed, `CHANGELOG.md` or the upgrade notes in the README have an entry for it | Automatic |
| Who can and can't use each route | Test |
| It starts with only itself and what it needs, and also when the optional ones are taken away one by one | Test |
| A fresh install and an upgrade from the previous version both run, on the kind of database that's really used | Test |
| Functions called by others don't commit | Test, wrapped in `no_commit` from `eavekit.check`. It sees only `db.commit()` and `db.rollback()`, not a commit made on the connection |
| No dead IDs are left after a cleanup event | Test |
| After disabling and enabling again, data and permissions are still there | Test |

### How to write it (draft)

- Write each thing in only one place. Defaults of settings, names of permissions and definitions of tables all follow the plugin's declarations, and the site reads them directly and doesn't copy them.
- One file does one thing. Over 500 lines, consider splitting it. This is only a reminder and doesn't block anything.
- When removing an old form nobody uses, do it as a separate change and put it in the changelog.
- List in the README any path that's used directly from outside the repository, such as a file called by a deployment script, and check it before moving the file.

### Split out of an older site (draft)

1. Route paths, response formats, permissions, table names and column names haven't changed. Save a list before splitting, and compare with a tool afterward.
2. The database from before the split can be upgraded directly and used. This has been tried with the old structure and data.
3. Old links in notifications, emails and printed labels still open.
4. First only move the code without changing behavior, and change other things after that's merged. Don't do both in one change.
