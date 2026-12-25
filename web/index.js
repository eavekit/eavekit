// 薄框架的前端部分：把各插件的菜单和页面合到站点里。不含任何样式和组件，长什么样由站点决定。
//
// 站点给 host：{ api, can }。can(perm) 判断当前登录的人有没有权限。
// api.get(path, params, options)、api.post(path, body, options) 发请求并返回数据，path 不含站点的前缀。
// 出错时抛 Error，message 能给人看，status 是状态码，没连上是 0。
// 插件给 menus，每项至少有 path、title、component，其余字段原样交给站点的侧栏和路由用。

export const PROTOCOL = [0, 1] // 插件协议的版本，和后端一致。0.x 时小版本不同就当不兼容

export function definePlugin(plugin) {
  if (!plugin.name) throw new Error('插件要写 name')
  return { protocol: '', requires: [], menus: [], ...plugin }
}

// 没写版本的是旧插件，不查
function checkProtocol({ name, protocol }) {
  if (!protocol) return
  const [major, minor] = /^\d+\.\d+$/.test(protocol) ? protocol.split('.').map(Number) : []
  if (major !== PROTOCOL[0] || minor > PROTOCOL[1] || (major === 0 && minor !== PROTOCOL[1])) throw new Error(`插件 ${name} 要插件协议 ${protocol}，框架现在是 ${PROTOCOL.join('.')}`)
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
  return { host, names, has: (name) => names.includes(name), menus: plugins.flatMap((p) => p.menus) }
}
