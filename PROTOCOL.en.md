# The EaveKit (屋檐) protocol

[简体中文](PROTOCOL.md) | English

Version: 0.1

EaveKit is a thin framework that lets different website admin panels share the same set of plugins. The site brings login, the database and the look. Plugins bring the features. The framework connects the two. You can build against this protocol without looking at how any other site is written.

The Chinese version is the main one. If the two differ, the Chinese version applies.

## Where to start

The protocol is split into seven parts by topic, and this page is the index. Section numbers run through all the parts and didn't change when the protocol was split. When something says “section N of the protocol”, look it up in this table.

| Part | Sections | Who needs it |
|---|---|---|
| This page | 1 Versions and compatibility, 2 Who is responsible for what, 15 The smallest example, 16 Not settled yet | Everyone |
| [Writing a plugin](protocol/en/plugin.md) | 3 Declaring a plugin, 4 Routes, 5 Tables and upgrades | Plugin authors |
| [Between plugins](protocol/en/between.md) | 6 Shared slots and events, 7 Capabilities | Plugins that work with other plugins |
| [Common capabilities](protocol/en/abilities.md) | 8 Basic capabilities | Anyone using or providing login, mail, search, approvals and the like |
| [The site](protocol/en/site.md) | 9 What the site provides | Anyone adding plugins to their own site |
| [Front end](protocol/en/web.md) | 10 Front end | Anyone writing pages, on either side |
| [Packaging and installing](protocol/en/package.md) | 11 Packaging, installing, disabling and removing, 14 Turning on, installing and updating from the admin panel | Plugin publishers and server administrators |
| [Safety and checks](protocol/en/safety.md) | 12 Safety boundaries, 13 Easy to maintain | Everyone. Use it as a checklist in reviews |

- Writing your first plugin: follow [Write a plugin](docs/en/write-a-plugin.md) once, then read sections 3 to 5.
- Connecting your first site: follow [Connect a site](docs/en/connect-a-site.md) once, then read sections 9 and 12.
- Looking up a name: see the [API reference](docs/api.md) (Chinese).

The protocol gives the rules and the reasons, the tutorials show how, and the API reference lists names and parameters. If they disagree, the protocol applies.

Each subsection has a **status** after its heading:

- **Settled**: the framework already works this way and has tests for it. Things may be added but not changed.
- **Trial**: it's in the code and tested, but few plugins have used it, so it may change.
- **Draft**: a direction and a form. There's no code yet, or only part of it. It's written down so it can be tried on real features first.

There are two kinds of rules. Some are checked by the framework at startup. Others can only be caught by the check tool, tests and reading the code. [The table in section 12](protocol/en/safety.md#who-checks-what-settled) says which is which.

## A few terms

| Term | Meaning |
|---|---|
| Site | The admin panel of a website. It inherits from `Host` and tells the framework who is signed in and where the database is |
| Plugin | One feature. It inherits from `Plugin` and brings its own routes, tables and logic |
| Framework | `Kit`, which connects the site and the plugins |
| Capability | A feature that different providers can fill, such as sending mail. The user of it says what they need, not whom they need it from |
| Slot | A way to ask everyone “who has something to put here?”, such as the small number on a menu item |
| Event | A way to tell others that something happened. One kind succeeds or fails together with your own change. The other is sent after the commit |
| Block | A piece of interface drawn by a plugin. The owner decides where it goes |

## 1. Versions and compatibility

### Protocol versions (settled)

- A version is “major.minor”. Both the back-end and front-end halves of a plugin write `protocol = "0.1"`. A mismatch is an error at startup.
- **0.x isn't stable yet**: a different minor version counts as incompatible, so a `0.1` plugin can't be installed on a `0.2` framework. Every minor version comes with a list of changes that says what replaces each old form.
- **From 1.0 on**: different major versions are incompatible. Minor versions only add things, and a plugin works as long as the framework's minor version is at least the one the plugin asks for.
- A plugin that doesn't write `protocol` can't be installed, on the back end or the front end.
- Changing a settled rule makes a new minor version. Adding something on trial or making the wording clearer doesn't.

### Framework versions (settled)

The framework's code has its own version, such as `0.1.21`, which you read from `eavekit.VERSION`. Which framework versions a plugin needs goes in the dependencies of its package. See [section 11](protocol/en/package.md#11-packaging-installing-disabling-and-removing).

## 2. Who is responsible for what

### Three roles (settled)

| | Takes care of | Leaves alone |
|---|---|---|
| Framework | Checking declarations, merging routes, creating and upgrading tables, passing messages between plugins, scheduling, starting and stopping | Any specific feature, any page |
| Plugin | The data, routes and logic of one feature | Who the current user is, what things look like, other plugins' data |
| Site | Which plugins are installed, where login comes from, who gets which permissions, the look, configuration, deployment and backups | How a plugin works inside |

Things many features need, such as login, single sign-on, notifications, files and approvals, are plugins too. They offer themselves to others as the “capabilities” of [section 8](protocol/en/abilities.md), so they can be replaced.

### Should it be a plugin? (draft)

Ask three questions. If two or more answers are “yes”, make it a plugin:

1. Does everything else still work without it?
2. Does it have its own data or pages?
3. Would another site want it, or does it need its own on/off switch?

Examples that shouldn't be plugins: small helpers such as time, paging and encryption belong in an ordinary function library. Something used by only one site and tied to its look stays in the site.

How big to make it: if two features are always changed together and installed together, put them in one plugin. The protocol doesn't care how you arrange folders inside a plugin. To let people turn off one small part of a plugin, use an ordinary setting, not a plugin inside a plugin.

## Small web plugins (draft)

Static websites are generated by SunTile. Its features are a different kind of plugin: written in JavaScript, run only during the few seconds it takes to generate the pages, with no database and no `Host`. How to write them is in `docs/plugins.md` of the SunTile repository. This page lists only what they share with this protocol:

- `protocol` uses the same number. If it doesn't match, nothing is generated.
- They handle only data and addresses, and the theme draws them. This is the same rule as “plugins provide only logic” in section 10.
- An unknown name, an unknown setting, or two plugins generating the same address stops the run with an error. The text of encrypted posts is never handed to small plugins.
- The built-in ones live in the SunTile repository. They don't carry the `eavekit-plugin` topic, which is only for admin panel plugins.

## 15. The smallest example

[examples/notes.py](examples/notes.py) is a complete plugin and site that uses only settled parts and runs from a single file. Its README is [examples/notes.md](examples/notes.md) (Chinese).

## 16. Not settled yet

### To be tried before settling

- Sections 7 and 8 have been walked through on paper with “an approval extends a deadline, a meeting turns into tasks, a member hands over their work, a plugin is disabled”. They still need to be tried with real approvals and notifications before deciding what becomes settled.
- Whether to record events so they can be sent again after a power failure.
- What to do about long polling and scheduled tasks when several processes run at once. For now only a single process is guaranteed.
- Whether handing work to other machines belongs in the protocol, or each plugin does it on its own.
- Whether rate limiting by count, one-time credentials and vectors should become replaceable capabilities like `cache`. For now rate limiting belongs to `safety`, and plugins handle the other two themselves.

### Rules that are set but not yet enforced by the framework

If you follow the rules, nothing goes wrong. If you break them, the framework currently doesn't tell you. Once a check is added, the row is removed from here.

| Section | Rule | What framework 0.1.33 really does |
|---|---|---|
| 6 | A plugin sends only its own events | Not checked at startup. `eavekit.check` catches those whose name is written out directly |
| 5 | A plugin doesn't detect the database itself or open its own connections | Not checked. You only find out by running the tests on another kind of database |
| 7 | A plugin's own capability is named “plugin.capability” | Not checked |
