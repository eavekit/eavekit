// 薄框架的前端部分：把各插件的菜单和页面合到站点里。不含任何样式和组件，长什么样由站点决定。
//
// 站点给 host：{ api, can }。can(perm) 判断当前登录的人有没有权限。
// api.get(path, params, options)、api.post(path, body, options) 发请求并返回数据，path 不含站点的前缀。
// 出错时抛 Error，message 能给人看，status 是状态码，没连上是 0。
// 插件给 slots：{ 位置名: 数据或函数 }，往别的页面放东西，名字和后端的对应，只在一个站点用的以 site. 开头。
// 插件给 keys：{ 按键: { title, run } }，全站有效的快捷键，两个插件用同一个就报错。
// 插件给 moved：{ 旧地址: 新地址 }，页面搬家后旧链接照样能开，长期保留。
// 插件给 menus，每项至少有 path、title、component，其余字段原样交给站点的侧栏和路由用。
// 插件给 blocks：界面上的一块，写明适配了哪些位置、建议放哪，最后放哪由站长定，见 arrange 和协议第 10 节。

export const PROTOCOL = [0, 1] // 插件协议的版本，和后端一致。0.x 时小版本不同就当不兼容

export function definePlugin(plugin) {
  if (!plugin.name) throw new Error('插件要写 name')
  return { protocol: '', requires: [], menus: [], slots: {}, keys: {}, moved: {}, blocks: [], ...plugin }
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

// 界面上公用的位置。站点有哪几种就支持哪几种，每个站点都有的只有 page
export const PLACES = {
  page: '单独一页', side: '侧边栏', dialog: '弹窗', home: '首页',
  top: '顶栏', settings: '设置页', notice: '每页最上面'
}
// 除了上面这些，还有别的页面里的开头和末尾，例如 posts.start、posts.end，和只在一个站点用的 site.
const isPlace = (name) => Object.hasOwn(PLACES, name) || /^[a-z][a-z0-9_-]*\.(start|end)$/.test(name) || /^site\../.test(name)

// 一个插件的全部块。老插件只写 menus 的，每一页当成一块只适配了 page 的，old 是真。
// 不认识的位置多半是新框架才有的，说一声就当没写；strict 时报错，给插件自己的测试查错字
function blocksOf(plugin, strict = false) {
  const own = (plugin.blocks ?? []).map((b) => {
    const say = (what) => { throw new Error(`插件 ${plugin.name} 的 ${b.id ?? '一块'}${what}`) }
    const menu = plugin.menus?.find((m) => b.path && m.path === b.path)
    const { id, order = 50 } = b, wrote = b.fits ?? [], fits = wrote.filter(isPlace), odd = [...wrote, ...(b.at ?? [])].filter((p) => !isPlace(p))
    const wish = (b.at ?? []).filter(isPlace), at = wish.length ? wish : fits.slice(0, 1)
    const path = b.path ?? (fits.includes('page') ? `/${plugin.name}/${id}` : undefined) // 没写地址的都用这个，换个站点链接也一样
    const all = { ...menu, ...b, ...(path && { path }), fits, at, order, old: false, plugin: plugin.name, key: b.path ? `${plugin.name}:${b.path}` : `${plugin.name}.${id}` } // 有地址的按地址认，老插件改成新写法后，站长挪过的还在
    if (!/^[a-z][a-z0-9_]*$/.test(id ?? '')) say('没有写对 id')
    if (!all.title || !all.component) say('要写 title 和 component')
    if (!wrote.length) say('要在 fits 里写适配了哪些位置')
    if (odd.length && strict) say(`写了不认识的位置 ${odd[0]}`)
    if (odd.length) console.warn(`插件 ${plugin.name} 的 ${id} 写了不认识的位置 ${odd.join('、')}，当它没写`)
    const extra = at.find((p) => !fits.includes(p))
    if (extra) say(`建议放在 ${extra}，但没有适配它`)
    if (!Number.isFinite(order)) say('的 order 要是数字')
    return all
  })
  const lost = own.find((b, i) => !plugin.blocks[i].path && b.path && plugin.menus?.some((m) => m.path === b.path))
  if (lost) throw new Error(`插件 ${plugin.name} 的 ${lost.id} 没写 path，默认的 ${lost.path} 已经是菜单里的一页。是同一页就写上 path`)
  const old = (plugin.menus ?? []).filter((m) => !own.some((b) => b.path && b.path === m.path)).map((m) => ({
    ...m, key: `${plugin.name}:${m.path}`, plugin: plugin.name, fits: ['page'], at: ['page'], order: 50, old: true
  }))
  const all = [...old, ...own], twice = all.find((b, i) => all.findIndex((x) => x.key === b.key) !== i)
  if (twice) throw new Error(`插件 ${plugin.name} 有两块都叫 ${twice.id ?? twice.path}`)
  return all
}

/** 单独查一个插件写得对不对，不对就抛错。一个个加载插件的站点先查再放进 createKit，坏的那个就不连累别的。 */
export function checkPlugin(plugin, { strict = false } = {}) {
  checkProtocol(plugin)
  blocksOf(plugin, strict)
}

/** 算出每一块现在放在哪，返回 [{ block, places, why, forced, failed, wanted }]，按同一个位置里的先后排好。
 *
 * places 站点有的位置；moves 站长改过的 { 块: { at, force, order, off } }；broken 出过错的，写成「块@位置」。
 * fixed 站点定死的块，不听 moves。can(权限) 和 on(插件名) 不给就都算有。
 * why：moved 站长放的，suggested 作者建议的，fallback 想放的地方不行退到这里，off 关掉了，nowhere 没有地方能放。
 * forced 是放在没适配的位置，插件更新后适配了就自动变回假。没有权限、插件没开的不在结果里。 */
export function arrange(blocks, { places = ['page'], moves = {}, broken = [], fixed = [], can = () => true, on = () => true } = {}) {
  const has = new Set(['page', ...places]), bad = new Set(broken)
  const order = (b) => (fixed.includes(b.key) ? undefined : moves[b.key]?.order) ?? b.order
  return blocks.filter((b) => on(b.plugin) && (!b.perm || can(b.perm))).map((block) => {
    const move = fixed.includes(block.key) ? {} : moves[block.key] ?? {}, { fits } = block
    const put = (places, why) => ({ block, places, why, forced: why === 'moved' && !fits.includes(places[0]), failed: false, wanted: move.at ?? '' })
    if (move.off) return put([], 'off')
    let failed = false
    if (move.at) {
      const fit = fits.includes(move.at)
      failed = !fit && !!move.force && bad.has(`${block.key}@${move.at}`)
      if (has.has(move.at) && (fit || move.force) && !failed) return put([move.at], 'moved')
    }
    const back = block.at.filter((p) => has.has(p)), next = fits.find((p) => has.has(p))
    const got = back.length ? put(back, move.at ? 'fallback' : 'suggested') : next ? put([next], 'fallback') : put([], 'nowhere')
    return { ...got, failed }
  }).map((x, i) => [x, i]).sort(([a, i], [b, j]) => order(a.block) - order(b.block) || i - j).map(([x]) => x)
}

export function createKit({ host, plugins = [], strict = false }) {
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
  const blocks = plugins.flatMap((p) => blocksOf(p, strict))
  // 往这个位置放了东西的插件，按安装先后：[{ plugin, value }]。没人放就是空的
  const slot = (name) => plugins.filter((p) => Object.hasOwn(p.slots ?? {}, name)).map((p) => ({ plugin: p.name, value: p.slots[name] }))
  return { host, names, has: (name) => names.includes(name), menus, slot, keys, moved, blocks, arrange: (now) => arrange(blocks, { can: host.can?.bind(host), ...now }) }
}
