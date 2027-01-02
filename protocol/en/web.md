# Front end

[简体中文](../web.md) | English

Section 10 of the [protocol](../../PROTOCOL.en.md): how the web half connects. Longer examples are in the [cookbook](../../docs/cookbook.md) (Chinese).

## 10. Front end

### What each side provides (settled)

- A plugin provides only logic, with no styles, and depends only on Vue 3.5 or later. The site writes the pages.
- The framework's front-end package is `eavekit-web`. A plugin's is `eavekit-<name>-web`, with underscores in the short name turned into hyphens.
- A plugin declares itself with `definePlugin({ name, protocol, blocks })`. `name` matches the back end. Dependencies are written only on the back end.
- The site connects everything with `createKit({ host, plugins })`, which checks for duplicate names, versions and page paths. Both go into one object.
- Everything in the interface is a block in `blocks`, including full pages. See [Where blocks go](#where-blocks-go-trial). Two pages with the same path are an error at startup. Blocks placed as `page` go into the menu, and the site decides how they're grouped.

<!-- 片段 -->
```js
import { createKit, definePlugin } from 'eavekit-web'

const notes = definePlugin({ name: 'notes', protocol: '0.1', blocks: [{ id: 'page', title: 'Notes', component: Page, path: '/notes', fits: ['page'] }] })
const kit = createKit({ host: { api, can }, plugins: [notes] })
```

The `host` given by the site:

| Name | Agreement |
|---|---|
| `can(perm)` | Whether the current user has a permission. Without it, everyone counts as having all of them, so a site with different permissions must provide it |
| `api.get(path, params, options)`, `api.post(path, body, options)` | Give the data directly. `path` is the path declared by the back end, and the site adds the prefix |
| `zone` | Optional. The name of the site's time zone, such as `Asia/Shanghai`. A wrong one causes an error when a time is shown. Times on pages follow it, or the device's time zone if it's missing. The site may fill it in a little later, so read it when showing something and don't store it in advance |
| `lang` | Optional. The language in use, such as `zh-CN` or `en`. Make it reactive, so the page changes with it. Chinese if missing |
| `options.signal` | For canceling. The site may ignore it, so plugins have to discard outdated results themselves |
| On failure | Throws an `Error` whose `message` can be shown to people. `status` is the status code, or 0 if it couldn't connect |

A plugin that needs other request methods lists them clearly, and the site passes them in. Hiding something on the front end is only for looks. What the routes check always decides permissions.

### Other pages, shortcuts and moved pages (trial)

`definePlugin` also accepts:

- `slots`, which puts data and logic on other pages. Names match those on the back end. Get them with `kit.slot(name)`.
- `keys`, shortcuts that work across the site, as `{key: {title, run}}`. Two plugins using the same one is an error. Get them with `kit.keys`.
- `moved`, as `{old path: new path}`, so old links still open after a page has moved. Keep it for good. Get it with `kit.moved`.

### Where blocks go (trial)

A plugin lists each piece of its interface in `blocks`, saying which places it was made for and tried in, and where it suggests going. The owner decides the final place in the admin panel, and can move, reorder and turn off blocks.

```js
const Pending = {} // A component
const blocks = [{
  id: 'pending', title: 'Comments to review', component: Pending,
  fits: ['side', 'home', 'top'],   // Places it's been adapted to
  at: ['side'],                    // Suggested places, chosen from fits. The first one if left out
  perm: 'comments:manage', order: 50
}]
```

| Place | Where it is |
|---|---|
| `page` | A page of its own, in the menu. Every site has it |
| `side` | The sidebar, folded into a button on phones |
| `dialog` | A dialog. The site provides a button to open it |
| `home` | A block on the home page |
| `top` | A button in the top bar |
| `settings` | A section of the settings page |
| `notice` | A notice at the very top of every page |
| `posts.start`, `posts.end` | The start and end of another page. The first part is that page's name, and other pages work too |

Every block needs an `id` (starting with a lowercase letter, with only lowercase letters, numbers and underscores), a `title`, a `component` and `fits`. `perm`, `order` and `path` are optional. `order` is 50 if left out, and smaller numbers come first.

Places used on only one site start with `site.`. Any other unknown name is mentioned in the browser console and treated as not written. It's most likely a place only a newer framework has, and that mustn't keep the whole page from opening. In a plugin's own tests, use `strict: true` so that typos are errors. A short message after finishing something isn't a place. The site's own messages do that. All of this is drawn in the interface, and is separate from the slots of section 6, where the back end hands over data.

- **Where it goes**, in order: where the owner moved it, where the author suggests, and the other places it fits. If the site doesn't have one, the next is used, without an error. If there's none at all, the admin page for arranging blocks says so. A block can't just go missing. If several places are suggested, it goes in all of them.
- **Forcing**: the owner can put a block in a place the author didn't adapt it to. Normally only the adapted places are listed. The others are under “More”, with a note before you click: “The author hasn't tried this. It may not display completely.” If it fails there, only this block isn't shown, it's recorded in `broken`, and it goes back to its original place. If an update adapts the plugin to that place, the reminder disappears by itself.
- **What can't be forced**: permissions stay as they are. Someone without `perm` can't see the block anywhere, and routes still have to check permissions themselves. The box for verifying identity belongs to the site. It isn't a block, and plugins can't move it. While it's open, no other dialog may open, so it can't be covered. If the site wants to fix a block in place, it lists it in `fixed`.
- **Path**: a block that fits `page` and has no `path` gets `/plugin/id`. It's the same on every site, so that it can be listed in `moved` later.
- **When broken**: each block is wrapped separately, so a failure affects only itself. If it fails in a place it fits, it stays there, says so, and can be tried again. There's a ready-made wrapper, `Block` in `eavekit-web/block.js`. It emits `failed` on an error, and also carries the `data-plugin` needed for the style scope below.
- **Components** receive `place`, so they know where they are. In dialogs and a folded sidebar they also receive `close`, to be called when done. Use container queries for width, not the window width.
- **Dialogs** are provided by the site. Esc closes them, focus returns to the button that opened them, and they don't run off the screen on phones.
- **Looks** follow “Ready-made pages and styles” below and use only those variables.
- **To add places to a page**, add them to `fits` of the same block, and don't write another block. If `path` doesn't change, the place the owner moved it to is kept.
- **Asking the site for help**: small blocks often need to open a full page, say something or change a setting. The site provides the following on `host`. All are optional. Plugins check whether one is there before using it, and don't show the button if it isn't:
  - `host.go(path)` opens a page from the plugin's own menu. `path` is written the same way as in the menu.
  - `host.say(text)` shows a short message. Without it, say it inside your own block.
  - `host.saveSetting(key, value)` saves one of the plugin's own settings. The site asks for identity verification if needed. If it wasn't saved, it throws an error.
  - `host.changed(prefix)` is how many POSTs to paths starting with `prefix` have succeeded. It's reactive. Watch it to fetch your data again when it was changed elsewhere.

### How the site arranges blocks (trial)

`kit.arrange({ places, moves, broken, fixed })` works out where each block goes. A page that has other places inside it, such as a post page, is provided by the site itself and isn't treated as a block.

| Give it | Written as |
|---|---|
| `places` | The places the site has, such as `['side', 'home']`. `page` is always there |
| `moves` | What the owner changed, as `{ block key: { at, force, order, off } }`, stored by the site. `at` is where it goes, `force` puts it there even if it isn't adapted, `order` is its position, and `off` turns it off |
| `broken` | Forced ones that failed, as `['block key@place']` |
| `fixed` | Keys of blocks the site has fixed, which ignore `moves` |
| `on(plugin name)` | Whether a plugin is on. Without it, all count as on |

**A block's key** is “plugin.id”, or “plugin:path” if it wrote its own `path`, such as `comments.pending` and `notes:/notes`. It's stored in the database, so `id` and `path` don't change after release.

It returns a series of `{ block, places, why, forced, failed, wanted }`, already in order. Blocks without permission or that aren't on are left out:

- `places` is where it is now. Empty means it isn't placed.
- `why` is the reason: `moved` by the owner, `suggested` by the author, `fallback` because the wanted place wasn't possible, `off` because it's turned off, or `nowhere` because there's no place for it.
- `forced` means it's in a place it isn't adapted to, `failed` means it was forced and failed, and `wanted` is where the owner wants it.

Places for small web plugins are also named “page.start” and “page.end”, but those are drawn when the pages are generated. The theme decides them, and they can't be moved in the admin panel.

### Ready-made pages and styles (trial)

- **Ready-made pages**: a plugin can also bring a set of pages in a separate package. Colors, fonts and spacing use only the CSS variables below and are never hard-coded. If the site doesn't define one, the package's default is used: `--ground` the page background, `--tile` the background of a tile, `--ink` body text, `--soft` secondary text, `--line` thin borders, `--link` links, `--sun` and `--on-sun` the background and text of the current item, `--good` and `--bad` text for right and wrong, `--round` rounded corners, and `--sans`, `--mono` and `--head` the fonts for body text, code and headings. When the variables change, light and dark change with them, and the page doesn't need to know which is in use.
- **Styles don't leave their own page**: the site wraps a plugin's page in `<div data-plugin="plugin name">`. Every style of the plugin is written under that scope, such as `[data-plugin="notes"] h2`, and placed in `@layer plugin`. The site's own styles aren't in a layer, so the site always wins. Don't change `html`, `body` or `:root`, and don't use global tag selectors. Names of animations and dialog classes start with the plugin's name. A dialog that has to be attached to the outermost level of the page carries the same `data-plugin` itself.

### Languages (trial)

Files and format are the same as on the back end. See [section 3](plugin.md#languages-trial). The function that gives you text is `t`. Call it each time you show something, and don't store the result in advance:

<!-- 片段 -->
```js
import { createT } from 'eavekit-web/i18n.js'
import zh from './locales/zh-CN.json' with { type: 'json' }
import en from './locales/en.json' with { type: 'json' }

const t = createT({ 'zh-CN': zh, en }, () => host.lang)
```

For the name of a block, add `label: () => t('page.title')` and keep `title` in Chinese: older frameworks know only `title`, and newer ones read `label` when it's needed. English is usually longer than Chinese, so buttons and headings have to be able to wrap or grow. Check it at phone width too.

### To be added (draft)

- **Shell**: the login page, sidebar and settings page come from the site. There may be a ready-made shell package later. Using it is up to the site, and plugins can't depend on it.
- **Numbers in the menu**: `badge` on a menu item, a function that returns a number.
- **Shortcuts for one page**: `keys` on a menu item, which work only on that page. Ones that work across the site already exist, as described above.
- **Going to another plugin**: don't hard-code paths. Ask `look` for a link with the kind and the ID. If the other plugin isn't installed, don't show it as a link.
