# Packaging and installing

[简体中文](../package.md) | English

Sections 11 and 14 of the [protocol](../../PROTOCOL.en.md): how a plugin is packaged, how a site installs it, and what happens when it's turned off, breaks or is updated. For the steps of a release, see [Releasing](../../docs/release.md) (Chinese).

## 11. Packaging, installing, disabling and removing

### Names and entry points (trial)

- One repository per plugin, with the back end, front end, README and tests in it. Start from the template repository. Its automatic checks refer to the shared one in the framework repository, by the framework's version tag, such as `plugin.yml@v0.1.5`, not `@main`. After creating the repository, turn on “Automatically delete head branches”.
- Names are derived from the short name. Underscores become hyphens in the names of the repository and packages:

| | When the short name is `find_time` |
|---|---|
| Repository | `eavekit-plugin-find-time`, the same inside and outside the organization, so a search by name finds them all |
| Python package | `eavekit_find_time` |
| Back-end distribution | `eavekit-find-time` |
| Front-end distribution | `eavekit-find-time-web` |

- Give the repository the topic `eavekit-plugin`, so one search finds them all. Anyone can add a topic, so **being found doesn't mean it can be trusted**. Whether it can be installed depends only on the sources registered by the site. A plugin just for yourself can stay in your own repository and still follows the protocol.
- The back-end and front-end distributions have the same version. The framework is a separate distribution.

**README**: the package has only one, the `README.md` at the top of the repository, which goes into the distribution through `readme` in `pyproject.toml`. One inside the back-end package isn't recognized.

**Where the plugin class is**: write it in `pyproject.toml`, so tools and configuration don't need to be told separately:

```toml
[project.entry-points."eavekit.plugins"]
find_time = "eavekit_find_time:FindTime"
```

### Icons (trial)

- The icon is `icon.svg` in the back-end package, next to `__init__.py`. The name is fixed and doesn't need declaring, and the admin panel can get it even when the plugin isn't enabled. Draw it on a `0 0 24 24` grid, with `currentColor` for lines and `var(--eave-accent, currentColor)` for solid areas. The site's theme decides light and dark. It can be at most 4 KB. Only elements and attributes that draw shapes are allowed, as listed in `eavekit/icon.py`. Without an icon, the site uses the default one.
- **Before putting an icon into a page, the site must filter it with `icon.of(plugin)` or `icon.clean(text)`**. This writes it again from a list of what's allowed and gives nothing if it doesn't qualify. A check at packaging time doesn't count, because a package may not have been made by the rules.

For how to draw one, see [Draw an icon](../../docs/icons.md) (Chinese).

### Versions (settled)

- Versions are “major.minor.patch”. Patch: behavior doesn't change. Minor: only adds things. Major: the site has to change how it connects. A released version never changes. To change something, release a new one.
- For every version, say clearly what changed, which protocol version it needs, whether it has upgrade steps, and whether you can go back to the previous version.

### Installing (trial)

- The site pins versions and checks file hashes. Nothing is upgraded automatically.
- Plugins write ranges, such as `eavekit>=0.1.1,<0.2`, and do the same for shared packages such as SunLatch. If each pinned one version, two plugins that aren't updated at the same time couldn't be installed together.
- These packages aren't in the public package registries yet, and with a range someone else could publish one with the same name. So first install the files you have yourself and have checked the hashes of, and then the plugins. The shared automatic checks do it this way.
- For private packages, you can put the built files directly into the site's repository, so the server needs no extra account. Add a `+` suffix to the version. Public registries don't accept such versions, so a package with the same name can't take its place.
- What to install is written in a list in the site's code, or in a [configuration file](../../docs/en/site-file.md) (trial): which plugins, versions and hashes, and settings. For keys, write only where to read them from. Secret settings aren't written there but filled in on the settings page of the admin panel, and writing one is an error at startup. For plugins just for yourself, write the folder. If what's installed doesn't match what's written, it's an error at startup. Changes need a restart.
- **The official list** (trial): the framework comes with a list of official plugins, with versions that were tested together, hashes, and whether each is on by default. It's written the same way as a site's configuration file. With `official = true` the site takes all of it, and then writes what it wants to change. Each plugin in the list still has its own repository. For those off by default, no code is imported, no tables are created and no tasks run until they're turned on. Login and Safeguards can't be turned off in the admin panel. You can also turn on installing from the admin panel, which is off by default. See section 14.

### Three states (trial)

A site that needs only “installed” and “not installed” can leave out disabling. With Plugin Manager, turning on and off takes effect right away, and removing needs a restart.

| | Enabled | Disabled | Removed |
|---|---|---|---|
| Data | Normal | Kept, and still upgraded and backed up | Kept. Dropping tables is a separate step that a person confirms |
| Routes | Normal | Answer 503. The site or Plugin Manager blocks them, not the framework | The path doesn't exist and answers 404 |
| Menu, slots, tasks, capabilities | Normal | None | None |
| Cleanup events | Handled | Those in `on` are still handled, so no dead IDs are left when it's enabled again | None |
| Permissions, settings | Normal | Kept | No longer listed. The site clears the stored values |
| Objects others point at | Normal | Shown as “Disabled content” | Same |

- If another plugin needs it, it can't be disabled, and the message says which one.
- After enabling it again, scheduled tasks missed in the meantime aren't made up. Daily ones missed on the same day are made up once.
- Removing only means it's no longer loaded. Export and have a backup before dropping tables.
- For how undecided requests end when you disable a plugin that submits approvals, see [section 8](abilities.md#approvals-draft).

### Broken plugins (trial)

- By default, if one plugin fails, the whole site doesn't start. Tests, the check tool and development all use this.
- The site can choose to skip instead: `Kit(..., tolerate=True)`. If checking, `setup`, merging routes, upgrading the database or `start` fails at any step, only that plugin is removed, with no half-finished menus or tasks left. Plugins that need it don't start either, and those that only optionally depend on it work as usual. The capabilities it provides count as missing. Its data isn't touched, and its tables are still listed in `kit.tables`.
- If a plugin that didn't start broke after everything was connected (when upgrading or in `start`), its routes answer 503. If it broke while connecting or merging routes, its routes were never added, so they answer 404.
- If a plugin breaks while being checked or in `setup`, the framework removes it and connects the others again, so `setup` of the good ones is called once more. `kit` is still the same, but `kit.host` and the capabilities in it are new, so don't store them. If `setup` broke halfway, the plugin's `stop` is called. So open threads and connections in `start`.
- If one plugin's database upgrade fails, the others go on. Those that need it aren't upgraded and aren't recorded as done. At the end `kit.prepare()` raises an error, and the upgrade command has to make it visible that not everything succeeded.
- The site's `user()` may ask a login plugin, because routes are merged only at `kit.router()`. An error in the site's own functions isn't blamed on a plugin. If not a single plugin is left, that's an error too.
- Each process looks only at itself. Something that fails briefly at startup may be stopped in only one process.
- `kit.broken` gives, for every plugin that didn't start, the reason for people to read (which can change language) and which plugin caused it. Details go only into the log. When you collect `monitor.checks` with `kit.ask`, they're included. The site's plugin page has to mark them too. A feature can't just go missing.
- **What can't be skipped**: a plugin that writes `essential = True`, together with what it needs. If one breaks, the whole site doesn't start as before. The site can choose to allow skipping these. Plugins that provide `login`, `safety` or `access` count even without writing it, and can't be made skippable or force-loaded. So write `provides` and `essential` directly in the class. If they're computed and the import fails, the framework can't tell that the plugin guards access.
- **If something guards access, losing it must make things stricter**. See rule 13 in [section 7](between.md#rules-trial). Not started and disabled both count as lost.
- Mistakes in the site itself are always errors, such as duplicate names, two providers of the same capability, two plugins with the same permission or route, or a wrong configuration file.
- **Forced loading**: if the protocol version or a dependency's version range doesn't match and the owner still wants to use the plugin, write `force={"plugin": "plugin version@framework version"}`. The framework version is `eavekit.VERSION`, as in `0.2.1@0.1.21`, not the protocol's 0.1. It lets only versions through, not missing dependencies or mistakes. It no longer applies once either version changes. `kit.forced` lists those currently running this way, and the page has to keep them marked.

## 14. Turning on, installing and updating from the admin panel

This is provided by the plugin [`eavekit-plugin-manager`](https://github.com/eavekit/eavekit-plugin-manager), and a site has it only if it's installed. What's written here is version 0.9.7. For how to connect it, every route and every command, see its README. This page lists only what plugins and sites have to keep to. Turning on and off and installing are two separate things, and you can have only the first.

### Turning on and off (trial)

The site uses its `LiveKit` instead of `Kit`. One click takes effect right away, without a restart. When a plugin is off, its routes answer 503, and its menu items, slots, scheduled tasks and capabilities are gone. Cleanup events are still handled. Data, permissions and settings are kept. If other plugins need it, those that will be turned off with it are listed first, and all are turned off once you confirm. If one of them can't be turned off, neither can it. Those listed in `fixed` can't be turned off, such as login, Safeguards and the plugin that manages permissions.

### Installing is split in two (trial)

| | The one guarding the service | The one that installs |
|---|---|---|
| What it does | Holds the port and starts and stops the real service | Fetches packages, checks signatures, unpacks, backs up, upgrades the database, decides which version to use, and goes back if it doesn't work |
| Database account | The everyday one, which can't change tables | One that can change tables, which only it has |
| Plugin code | Read-only | Writable |
| Which sources and authors it accepts | Can only leave a note asking to register one | The built-in official source, those in the configuration file, and those registered in the admin panel. It stores them all |

The two talk through a shared folder. The admin panel can only leave a note saying “which one to install” or “which source to add”. This separation exists only when they run in two containers. If they run in one, the admin panel side can also read the account that can change tables.

- Installing, updating, uninstalling, adding a source and trusting an author all require a recent identity check and are recorded in the audit log.
- **Nothing unsigned is ever installed**, and there's no way to skip this.
- **What it can't protect against**: the identity check is done by the admin panel program. If that program is compromised, an attacker can register their own source or author and then install a plugin they signed, which amounts to running code on the server. If that matters to you, keep the installing side stopped and start it only when you want to install something.

### Where to install from (trial)

- **Sources**: an address plus a public key. The address holds a signed index and the plugin packages. The official source is built in, needs no setup, can be disabled, and can be replaced in the configuration file. Those in the configuration file can be disabled in the admin panel but not changed or removed. Those added in the admin panel can be disabled and removed.
- **Pasting a link**: paste the address of an `.eave` file or a GitHub release page. Its signature has to be next to it. If the author hasn't been trusted, it isn't installed.
- **Pasting an install command**: `eavekit install drive` installs an official plugin and looks only in the official source and those in the configuration file. `eavekit install author/repository` installs someone else's, using the source and public key in `eavekit-plugin.json` at the root of the repository. Only the form is recognized, and it's never run as a system command. That file isn't signed, so the first time you still have to trust the author.
- **Trust the author first**: the first time you install a plugin by an author, you're shown the author, the source and the fingerprint of the public key. Check them and then trust. What you trust is the public key. You aren't asked again for the same key, but every installation still has to be confirmed. Adding a source in the admin panel doesn't mean trusting the author. The official source and those in the configuration file are trusted by default. You can withdraw trust at any time. After that, nothing by them can be installed or updated, and what's installed keeps running.
- **Authors and “Reviewed”**: a plugin class can list `authors`, which are GitHub usernames, and the page notes that the plugin filled them in itself. For plugins in the official source, the index applies and they're marked “Reviewed”. Other sources and plugins can't mark themselves.
- **Sticking to an author**: for plugins installed from a link or a source added in the admin panel, updates are accepted only from whoever signed the installed version.
- If several sources have the same project, it doesn't guess. The site says which one to use.
- Addresses entered in the admin panel connect only to external `https`, never to the internal network. The framework and Plugin Manager itself are updated only from the official source and those in the configuration file.
- The introductions, tags, interface languages, screenshots, release notes and needed capabilities in the plugin market all come from the signed index. The browser doesn't connect anywhere else.
- **Interface languages**: worked out from `locales/` in the package when the index is made, and written in `languages`, such as `["zh-CN", "en"]`. Plugins don't fill this in. A language counts only if both the back end and the front end are fully translated. The market can filter by it, and entries without it don't match any language.

### What happens during an installation (trial)

- **Look at the list first**: after you click install, it lists what will be installed and updated together, with sources, versions, what changed and why. What you confirm is this list. If a source or what's installed changes before it starts, it stops and asks you to look again. If a plugin it needs is disabled, the list says it will be turned on first.
- **Dependencies**: everything in `depends` of [section 3](plugin.md#depending-on-other-plugins-trial) is installed. If that isn't possible, it stops and says who asked for it. `suggests` is only a reminder and isn't installed automatically. Dependencies that already didn't match before don't block other plugins.
- **If it breaks**: if anything just installed, or anything that worked before the change, doesn't start, the site doesn't open and the whole set goes back. If tables were changed, the database goes back too. Once it has been open to the public, an old backup never overwrites new data.
- **Not too often**: the installing side acts only a limited number of times per hour, usually 12, so that a compromised web page can't keep the service down by installing and uninstalling again and again.
- **Trial installs and upgrades happen elsewhere**: both have to import the plugin's code. The site can provide `run_child(what, which generation)` to run them in a container with no network access and no view of the backups.
- **The address that asks whether it's healthy** can be reached only by the side guarding the service. From outside it looks as if there's no such address.

### Updating the framework (trial)

The framework and Plugin Manager itself can be updated in the admin panel too, and go back in the same way if it breaks.

- The guarding side and the installing side always use the ones that come with the image. Only the real service uses the updated ones, so if an update breaks, there's still a side that can go back. The two may differ only in the last number. For example, if the image has `0.1.12`, you can move to a later `0.1.x`, but not to `0.2`, which needs a new image. After the image is updated, older ones updated in the admin panel are no longer used. Before going back to an older image, switch these two back to the ones in the image. Plugin Manager has a command for it.
- Before updating, every installed plugin is checked. Those that don't support it, and those that can't start because of them, are on the list and are stopped after the change, with their data untouched. Those with a matching new version are updated together. Those that don't say whether they support it are listed. If one of them doesn't start after the change, the whole set goes back and the framework isn't changed.
- If one that can't be stopped (one that provides `login`, `safety` or `access`, or is marked `essential`) or one written into the site doesn't support it, the change isn't allowed, and the message says which one.
- So a plugin's package has to say which framework versions it supports, such as `eavekit>=0.1.12,<0.2`.

### Formats of packages and sources (trial)

- **A plugin package**, `name-version.eave`, is a zip made from the released distributions: `plugin.json` has the name, version, protocol, dependencies and capabilities, `py/` has the back-end code, `web/` has the front end, and there's a `README.md`. The same distributions always give exactly the same package, and the contents of a released version can't change.
- **A source** is a set of static files that can be on any website:

| File | Contents |
|---|---|
| `index.json` | The index: `format` is 1, `serial` is its number, which only goes up, `until` is when it expires, and `plugins` has one line for every version of every plugin, with the package's `sha256` |
| `index.sig` | The signature of the index |
| `name-version.eave` | A plugin package |
| `shots/fingerprint.webp` | A screenshot. It can also be png or jpg |

- An index expires after 90 days and has to be signed again before that. Extra or unknown items are skipped without an error.
- Screenshots go in `eavekit_<name>/shots/` of the plugin, at most 4, each up to 400 KB. They're optional.
- A single package can be signed too. The signature file is called `.eave.sig` and sits next to the package, and others can then install it by pasting the link.
- Keep the private signing key only on your own computer, not in GitHub's automated workflows.
- To publish a set of repositories together, use Plugin Manager's `shelf` command: it takes the latest releases, packages them, makes the index, and lists every one for a person to check before signing.

### Writing a plugin that can be installed from the admin panel (trial)

1. Don't take parameters when it's created. For things only the site knows, use configuration, settings or capabilities.
2. Use your own package name, such as `eavekit_notes`. The distribution contains only that one package and has an entry point. See [section 11](#names-and-entry-points-trial).
3. Have no module-level state, and do nothing on import. Write `name`, `title`, `protocol` and `version` directly in the class, without computing them.
4. Get capabilities with `kit.service(...)` when you need them, because the other plugin may just have been turned off.
5. `start` and `stop` pair up, and it works when stopped and started again.
6. If it has pages, put a `page.js` in the front-end distribution with the default export `host => definePlugin({ ... })`, and bring the page with the menu. Import only `vue`, `eavekit-web` and your own files. Write finished modules that don't rely on the browser to compile templates. For colors and fonts use only the variables of [section 10](web.md#ready-made-pages-and-styles-trial).
7. Steps that drop or rename columns always have `when="start"`. A version that has done such a step can't be replaced with an older one automatically. Going back has to include the database.
8. Bring few dependencies. All plugins and the site share one Python environment, and missing packages aren't installed for you.
9. If it stores files, list `storage` in `needs`. Before installing, it really tries to write one, and doesn't install if that fails.

A plugin that doesn't follow these still works, but has to be written into the site's own list.
