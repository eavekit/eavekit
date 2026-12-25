// 薄框架的前端部分：把各插件的菜单和页面合到站点里。不含任何样式和组件，长什么样由站点决定。
//
// 站点给 host：{ api, can }。can(perm) 判断当前登录的人有没有权限。
// api.get(path, params, options)、api.post(path, body, options) 发请求并返回数据，path 不含站点的前缀。
// 出错时抛 Error，message 能给人看，status 是状态码，没连上是 0。
// 插件给 slots：{ 位置名: 数据或函数 }，往别的页面放东西，名字和后端的对应，只在一个站点用的以 site. 开头。
// 插件给 keys：{ 按键: { title, run } }，全站有效的快捷键，两个插件用同一个就报错。
// 插件给 moved：{ 旧地址: 新地址 }，页面搬家后旧链接照样能开，长期保留。
// 插件给 menus，每项至少有 path、title、component，其余字段原样交给站点的侧栏和路由用。

export const PROTOCOL = [0, 1] // 插件协议的版本，和后端一致。0.x 时小版本不同就当不兼容

export function definePlugin(plugin) {
  if (!plugin.name) throw new Error('插件要写 name')
  return { protocol: '', requires: [], menus: [], slots: {}, keys: {}, moved: {}, ...plugin }
}

// 没写版本的是旧插件，不查
function checkProtocol({ name, protocol }) {
  if (!protocol) return
  const [major, minor] = /^\d+\.\d+$/.test(protocol) ? protocol.split('.').map(Number) : []
  if (major !== PROTOCOL[0] || minor > PROTOCOL[1] || (major === 0 && minor !== PROTOCOL[1])) throw new Error(`插件 ${name} 要插件协议 ${protocol}，框架现在是 ${PROTOCOL.join('.')}`)
}

// 把每个插件的同一种声明合成一份，重复的报错
function merge(plugins, kind, what) {
  const all = new Map()
  for (const p of plugins) {
    for (const [key, value] of Object.entries(p[kind] ?? {})) {
      if (all.has(key)) throw new Error(`插件 ${all.get(key).plugin} 和 ${p.name} 都用了${what} ${key}`)
      all.set(key, { plugin: p.name, value })
    }
  }
  return all
}

export function createKit({ host, plugins = [] }) {
  const names = plugins.map((p) => p.name)
  const twice = names.find((n, i) => names.indexOf(n) !== i)
  if (twice) throw new Error(`插件 ${twice} 装了两次`)
  for (const p of plugins) {
    checkProtocol(p)
    const lack = p.requires.find((n) => !names.includes(n))
    if (lack) throw new Error(`插件 ${p.name} 依赖 ${lack}，但没有装`)
  }
  const keys = [...merge(plugins, 'keys', '快捷键')].map(([key, { plugin, value }]) => ({ key, plugin, ...value }))
  const moved = Object.fromEntries([...merge(plugins, 'moved', '旧地址')].map(([from, { value }]) => [from, value]))
  const menus = plugins.flatMap((p) => p.menus)
  const still = menus.find((m) => Object.hasOwn(moved, m.path))
  if (still) throw new Error(`${still.path} 还有页面在用，不能写进 moved`)
  // 往这个位置放了东西的插件，按安装先后：[{ plugin, value }]。没人放就是空的
  const slot = (name) => plugins.filter((p) => Object.hasOwn(p.slots ?? {}, name)).map((p) => ({ plugin: p.name, value: p.slots[name] }))
  return { host, names, has: (name) => names.includes(name), menus, slot, keys, moved }
}
