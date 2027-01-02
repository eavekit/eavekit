# The site's configuration file

[简体中文](../site-file.md) | English

Each plugin's code stays in its own repository. Your site keeps just one file that says which plugins to install, which versions, and how they're set up. To see what changed when a plugin or version changes, you only need to look at this file.

If you don't want a file, you can still write `Kit(Site(), [Notes()])` in code. Both work.

## What it looks like

```toml
[plugins.notes]
version = "0.2.0"
sha256 = "the back-end package's hash from SHA256SUMS in Releases"
settings = { notes_max = 50 }

[plugins.door]                    # only for your own site, with its code in the site's repository
path = "plugins/door"

[plugins.comments]
version = "0.2.0"
sha256 = "…"
on = false                        # not for now, but keep the settings

[replace]                         # use something else for a plugin that another one needs. "site" means your site provides it
"eavekit/eavekit-plugin-mail" = "site"

[secrets]                         # only where to read them from. The values don't go in this file
vault_key = "env:SITE_VAULT_KEY"
mail_password = "file:/run/secrets/mail"
```

| Key | Value |
|---|---|
| `version`, `sha256` | Which version to install, and the hash of its back-end package |
| `web` | The hash of the front-end package. Needed for `--get` or `--web` |
| `path` | A folder in the site's repository that has the plugin's own `pyproject.toml`. Use either this or `version` |
| `on` | Listed plugins are on unless this is `false`. When off, its code isn't imported, its tables aren't created and its tasks don't run |
| `fixed` | If `true`, it can't be disabled in the admin panel. Use it for login, for example |
| `settings` | This site's defaults. Values changed in the admin panel take priority |
| `skip` | Lets this site skip the plugin when it's broken, even though the plugin says it can't be skipped. Not allowed for plugins that handle login, safeguards or permissions |
| `force` | Loads it even if versions don't match. Write `"plugin version@framework version"`, such as `"0.2.1@0.1.10"`. It stops applying when either version changes |
| `args` | Arguments for creating the plugin. Most don't need any. A value of `"secret:name"` is replaced by that entry in `[secrets]` |

Misspelled keys, settings that don't exist and installed versions that don't match all cause an error at startup that names the problem. A secret written directly in the file is caught when the file is read.

## The official list

Put `official = true` on the first line to bring in all official plugins, without copying versions and hashes yourself:

```toml
official = true

[plugins.login]
settings = { login_origin = "https://admin.example.com" }

[secrets]
safety_key = "file:keys/safety"   # the master key for Safeguards, created at first install. See below

[plugins.writing]                 # off by default in the list. Mentioning it turns it on
[plugins.publish]

[plugins.backup]
on = false                        # on by default, so say so if you don't want it
```

The list comes with the framework, in [`eavekit/official.toml`](../../eavekit/official.toml), and is written the same way as this file. The versions in it have been tested together. When you upgrade the framework, the list changes with it. To stay on a certain version, write `version` and `sha256` yourself.

| Default | Plugins |
|---|---|
| On | Safeguards, Login and Plugin Manager (these three can't be disabled in the admin panel), Backup |
| Off | Single Sign-On, Mail, Alerts, Comments, Publish, Writing, Site Deploy, Site Analytics, Search, Drive, Photo Recognition, Visitor Login, Sponsors, Downloads, Submissions, Database, Notes, Quick Transfer |

With Plugin Manager, use its `LiveKit` instead of `Kit`. If you don't want it, write `[plugins.manager]` with `on = false`.

The list applies only to sites that write `official = true`. Other sites aren't affected.

## Use it in your site

<!-- 片段 -->
```python
from eavekit import Host, Kit, site

here = site.read("site.toml")

class Site(Host):
    def setting(self, key, default=None):
        return changed.get(key, here.settings.get(key, default))   # changed holds what was changed in the admin panel, stored in the database

kit = Kit(Site(), here.plugins())
key = here.secret("vault_key")    # read it when you need it, and don't store it anywhere else
```

If you need to create plugins yourself, for example to pass in a function, or because each machine turns on different ones but database upgrades need them all, use `here.kinds()`. It returns the classes as `{name: class}`, including those that are off.

With Plugin Manager, write `Manager(folder, fixed=here.fixed)`. If you use `[replace]`, `skip` or `force`, add `**here.kit` when creating the `Kit`.

If your site may skip broken plugins, say so in both places: `Kit(Site(), here.plugins(tolerate=True), tolerate=True, **here.kit)`. Then even plugins that fail on import can be skipped.

## Install and check

```bash
python -m eavekit.site site.toml --get vendor             # download from Releases to vendor/ and check the hashes. Needs gh, signed in
python -m eavekit.site site.toml --pip > plugins.txt
pip install --no-deps --no-index --find-links vendor --require-hashes -r plugins.txt
python -m eavekit.site site.toml                          # check that what's installed matches the file. Run it before each deployment
python -m eavekit.site site.toml --web web/package.json   # check that the front end has the same versions
```

`--pip` lists only the plugins themselves, including those that are off, so turning one on needs no installation. Put the other packages they need in your site's own lock file. With uv, you can lock them together:

```bash
python -m eavekit.site site.toml --pip | uv pip compile pyproject.toml - --generate-hashes --find-links vendor -o requirements.lock
```

## Where keys come from

The site gives plugins the master key they need. Plugins don't read files themselves. On a new site, have one created at first install:

```bash
python -m eavekit.site site.toml --new-key safety_key
```

First write `safety_key = "file:keys/safety"` in `[secrets]`. The command creates 32 random bytes and writes them to that file, which only you can read. It doesn't show them, and it changes nothing if the file already exists. **Keep another copy somewhere other than the server.** If you lose the key, nothing encrypted with it can ever be opened again. Don't commit the folder with the key to your repository.

## Plugins installed from the admin panel

Plugins in this file are installed when you deploy. The admin panel shows them and can enable or disable them, but can't change their version. Plugins installed from the admin panel aren't written to this file: a program on the server shouldn't change what's in the repository, and on many sites the program folder is read-only. Plugin Manager lists both kinds and says where each came from. The same plugin can't be installed both ways.

## A new site

You need at least three things: this file, a `Host`, and a few lines of startup code. Write the `Host` as described in [Connect a site](connect-a-site.md), and replace the list in `Kit(Site(), [...])` with `here.plugins()`.
