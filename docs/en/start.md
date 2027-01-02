# Getting started

[简体中文](../start.md) | English

In a few minutes, you'll have a site running with one plugin in it.

## What you need

Python 3.12 or later. Start with SQLite, which needs no installation. In production, switch to PostgreSQL 14 or later. MySQL 8.4 and MariaDB 10.11 or later also work. You need Vue 3.5 or later only if you write a front end.

`eavekit` isn't on any public package index yet, so install it from this repository.

## Run it

```bash
git clone https://github.com/eavekit/eavekit && cd eavekit/examples
python3 -m venv .venv && . .venv/bin/activate
pip install -e .. uvicorn
uvicorn notes:app
```

In another terminal, ask how many notes there are:

```bash
curl http://127.0.0.1:8000/api/notes/count
# {"count":1}
curl http://127.0.0.1:8000/api/notes -H 'Content-Type: application/json' -d '{"text": "hello"}'
# {"ok":true}
curl http://127.0.0.1:8000/api/notes/count
# {"count":2}
```

The plugin wrote the first note itself when it was installed. You can also open `http://127.0.0.1:8000/docs` and click around.

Login in this example is fake, and everyone counts as the owner. The data is in memory and is gone when you stop the program.

## How it works

[`examples/notes.py`](../../examples/notes.py) is under a hundred lines and has three parts:

| Part | What it does |
|---|---|
| `Notes` | The plugin: one table, one upgrade step, one permission, one setting, one scheduled task, two routes |
| `Site` | The site: where the database is, who the current user is, what they may do |
| The last few lines | Create a `Kit`, create the tables, add the routes to the app |

## Try changing it

1. In `add`, delete `user=host.user("notes:edit"), ` and replace `user.id` with `1`, then restart. The framework stops you and says that `/notes` doesn't check who's calling.
2. Change it back, then add the line `needs = ("mail",)` to `Notes`. It says that the site doesn't provide `mail`.

Anything you forgot is reported at startup, not in the middle of the night.

## Next steps

- To build a plugin: [Write a plugin](write-a-plugin.md)
- To use plugins on your site: [Connect a site](connect-a-site.md)
