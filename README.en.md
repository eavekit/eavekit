<img src="docs/brand/banner.svg" width="100%" alt="EaveKit">

# EaveKit (屋檐)

[简体中文](README.md) | English

[![Version](https://img.shields.io/github/v/release/eavekit/eavekit?label=version)](https://github.com/eavekit/eavekit/releases/latest)
[![Tests](https://img.shields.io/github/actions/workflow/status/eavekit/eavekit/check.yml?event=pull_request&label=tests)](https://github.com/eavekit/eavekit/actions/workflows/check.yml)
[![Protocol](https://img.shields.io/badge/dynamic/regex?url=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit%2Fmain%2Feavekit%2Fprotocol.py&search=PROTOCOL%20%3D%20.%28%5B0-9%5D%2B%29%2C%20%28%5B0-9%5D%2B%29.&replace=$1.$2&label=protocol&color=blue)](PROTOCOL.md)
[![Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit%2Fmain%2Fpyproject.toml&label=Python)](https://www.python.org/downloads/)
[![License](https://img.shields.io/github/license/eavekit/eavekit?label=license)](LICENSE)

A lightweight framework for building a website's admin panel out of plugins. Login, backup, search, comments and other features are written once and shared by many sites.

The site provides login, a database and the look. Plugins provide the features. The framework connects the two: routes, tables, database upgrades and scheduled tasks.

## Example

```python
from eavekit import Plugin, public
from fastapi import APIRouter


class Hello(Plugin):
    name = "hello"
    title = "Hello"
    protocol = "0.1"

    def routers(self):
        api = APIRouter(prefix="/hello")

        @api.get("", dependencies=[public("Just a greeting, no data")])
        def hello():
            return {"say": "Come on in"}

        return [api]
```

The site adds the plugin to its list, and it's ready to use:

<!-- 片段 -->
```python
kit = Kit(Site(), [Hello()])
kit.prepare()
app.include_router(kit.router(), prefix="/api")
```

If a route doesn't say who can call it, the framework refuses to start and tells you which route it is.

## Install

Packages are published only on [Releases](https://github.com/eavekit/eavekit/releases). Check the hash after downloading, then install:

```bash
sha256sum -c --ignore-missing SHA256SUMS
pip install ./eavekit-*.whl
```

EaveKit isn't on PyPI or npm. Any package there named `eavekit`, `eavekit-web`, `sunlatch` or `eavekit-…` isn't ours, so don't install it. Install the framework before any plugin, so that `pip` doesn't download a package with the same name from PyPI.

## Documentation

Pages marked “Chinese” haven't been translated yet.

| Topic | Pages |
|---|---|
| Getting started | [Getting started](docs/en/start.md) |
| Writing plugins | [Write a plugin](docs/en/write-a-plugin.md), [Test a plugin](docs/en/test-a-plugin.md), [Cookbook](docs/cookbook.md) (Chinese), [Releasing](docs/release.md) (Chinese) |
| Connecting a site | [Connect a site](docs/en/connect-a-site.md), [The site's configuration file](docs/en/site-file.md), [Upgrading](docs/en/upgrade.md) |
| Names and errors | [API reference](docs/api.md) (Chinese), [Troubleshooting](docs/troubleshooting.md) (Chinese) |
| READMEs and icons | [Write a plugin's README](docs/plugin-readme.md) (Chinese), [Draw an icon](docs/icons.md) (Chinese) |
| Working on the framework | [Contributing](docs/contribute.md) (Chinese) |

## Protocol

Sites and plugins follow the same [protocol](PROTOCOL.md) (Chinese), currently version 0.1. It has seven parts by topic, and every section is marked as settled, trial or draft.

A plugin brings every file it needs, manages only its own tables, and says how to disable and remove it.

## Plugins

Each plugin has its own repository, named `eavekit-plugin-<short name>` and tagged [`eavekit-plugin`](https://github.com/search?q=topic%3Aeavekit-plugin+org%3Aeavekit&type=repositories). The simplest example is [Notes](https://github.com/eavekit/eavekit-plugin-notes). To write a new one, start from the [plugin template](https://github.com/eavekit/eavekit-plugin-template).

Since 0.1.32, the framework and the official plugins are available in Simplified Chinese and English. A site turns English on by setting `languages = ("zh-CN", "en")`.

## Changelog

See [CHANGELOG.md](CHANGELOG.md) (Chinese) for what changed in each version, how to upgrade, and whether you can roll back.

## License

[Apache-2.0](LICENSE). You're free to use and modify it. Files you change must say so.
