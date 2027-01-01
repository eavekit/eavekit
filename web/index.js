// 薄框架的前端部分：把各插件的菜单和页面合到站点里。不含任何样式和组件，长什么样由站点决定。
//
// 站点给 host：{ api, can }。can(perm) 判断当前登录的人有没有权限。
// api.get(path, params, options)、api.post(path, body, options) 发请求并返回数据，path 不含站点的前缀。
// 出错时抛 Error，message 能给人看，status 是状态码，没连上是 0。
// 插件给 slots：{ 位置名: 数据或函数 }，往别的页面放东西，名字和后端的对应，只在一个站点用的以 site. 开头。
// 插件给 keys：{ 按键: { title, run } }，全站有效的快捷键，两个插件用同一个就报错。
// 插件给 moved：{ 旧地址: 新地址 }，页面搬家后旧链接照样能开，长期保留。
// 插件给 blocks：界面上的一块，整页也是一块。写明适配了哪些位置、建议放哪，最后放哪由站长定，见 arrange 和协议第 10 节。

export const PROTOCOL = [0, 1] // 插件协议的版本，和后端一致。0.x 时小版本不同就当不兼容

export function definePlugin(plugin) {
  checkProtocol(plugin)
  return { slots: {}, keys: {}, moved: {}, blocks: [], ...plugin }
}

// 老写法和版本，写错了当场就报错，说清改成什么
function checkProtocol(plugin) {
  const { name, protocol } = plugin
  if (!name) throw new Error('插件要写 name')
  if ('menus' in plugin) throw new Error(`插件 ${name} 还写着 menus，这种写法不收了，每一页改成 blocks 里的一块：{ id, title, component, path, fits: ['page'] }`)
  if ('requires' in plugin) throw new Error(`插件 ${name} 还写着 requires，删掉它，依赖只写在后端的 depends 里`)
  if (!protocol) throw new Error(`插件 ${name} 没写 protocol，加上 protocol: '${PROTOCOL.join('.')}'`)
  const [major, minor] = /^\d+\.\d+$/.test(protocol) ? protocol.split('.').map(Number) : []
  if (major !== PROTOCOL[0] || minor > PROTOCOL[1] || (major === 0 && minor !== PROTOCOL[1])) throw new Error(`插件 ${name} 需要插件协议 ${protocol}，框架当前为 ${PROTOCOL.join('.')}`)
}

function checkDefined(plugin) {
  checkProtocol(plugin)
  if (!plugin.blocks || !plugin.slots) throw new Error(`插件 ${plugin.name} 要用 definePlugin 包起来`)
}

// 把每个插件的同一种声明合成一份，重复的报错
function merge(plugins, kind, what) {
  const all = new Map()
  for (const p of plugins) {
    for (const [key, value] of Object.entries(p[kind])) {
      if (all.has(key)) throw new Error(`插件 ${all.get(key).plugin} 和 ${p.name} 都用了${what} ${key}`)
      all.set(key, { plugin: p.name, value })
    }
  }
  return all
}

// 界面上公用的位置。站点有哪几种就支持哪几种，每个站点都有的只有 page
export const PLACES = {
  page: '独立页面', side: '侧边栏', dialog: '弹窗', home: '首页',
  top: '顶栏', settings: '设置页', notice: '全局通知栏'
}
// 除了上面这些，还有别的页面里的开头和末尾，例如 posts.start、posts.end，和只在一个站点用的 site.
const isPlace = (name) => Object.hasOwn(PLACES, name) || /^[a-z][a-z0-9_-]*\.(start|end)$/.test(name) || /^site\../.test(name)

// 一个插件的全部块。
// 不认识的位置多半是新框架才有的，说一声就当没写；strict 时报错，给插件自己的测试查错字
function blocksOf(plugin, strict = false) {
  const all = plugin.blocks.map((b) => {
    const say = (what) => { throw new Error(`插件 ${plugin.name} 的 ${b.id ?? '一块'}${what}`) }
    const { id, order = 50 } = b, wrote = b.fits ?? [], fits = wrote.filter(isPlace), odd = [...wrote, ...(b.at ?? [])].filter((p) => !isPlace(p))
    const wish = (b.at ?? []).filter(isPlace), at = wish.length ? wish : fits.slice(0, 1)
    const path = b.path ?? (fits.includes('page') ? `/${plugin.name}/${id}` : undefined) // 没写地址的都用这个，换个站点链接也一样
    const block = { ...b, ...(path && { path }), fits, at, order, plugin: plugin.name, key: b.path ? `${plugin.name}:${b.path}` : `${plugin.name}.${id}` } // 有地址的按地址认，站长挪过的存着这个键，不能改
    if (b.label) Object.defineProperty(block, 'title', { get: b.label, enumerable: true }) // 用时再取，换了语言就是新的
    if (!/^[a-z][a-z0-9_]*$/.test(id ?? '')) say('没有写对 id')
    if (!b.title || !b.component) say('要写 title 和 component')
    if (!wrote.length) say('要在 fits 里写适配了哪些位置')
    if (odd.length && strict) say(`使用了无法识别的位置 ${odd[0]}`)
    if (odd.length) console.warn(`插件 ${plugin.name} 的 ${id} 使用了无法识别的位置 ${odd.join('、')}，已忽略`)
    const extra = at.find((p) => !fits.includes(p))
    if (extra) say(`建议放在 ${extra}，但没有适配它`)
    if (!Number.isFinite(order)) say('的 order 要是数字')
    return block
  })
  const twice = all.find((b, i) => all.findIndex((x) => x.key === b.key) !== i)
  if (twice) throw new Error(`插件 ${plugin.name} 有两块都叫 ${twice.path ?? twice.id}`)
  return all
}

/** 单独查一个插件写得对不对，不对就抛错。一个个加载插件的站点先查再放进 createKit，坏的那个就不连累别的。 */
export function checkPlugin(plugin, { strict = false } = {}) {
  checkDefined(plugin)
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
  plugins.forEach(checkDefined)
  const keys = [...merge(plugins, 'keys', '快捷键')].map(([key, { plugin, value }]) => ({ key, plugin, ...value }))
  const moved = Object.fromEntries([...merge(plugins, 'moved', '旧地址')].map(([from, { value }]) => [from, value]))
  const blocks = plugins.flatMap((p) => blocksOf(p, strict))
  const paths = new Map()
  for (const { path, plugin } of blocks.filter((b) => b.path)) {
    if (Object.hasOwn(moved, path)) throw new Error(`${path} 还有页面在用，不能写进 moved`)
    if (paths.has(path)) throw new Error(`插件 ${paths.get(path)} 和 ${plugin} 的页面都用了地址 ${path}`)
    paths.set(path, plugin)
  }
  // 往这个位置放了东西的插件，按安装先后：[{ plugin, value }]。没人放就是空的
  const slot = (name) => plugins.filter((p) => Object.hasOwn(p.slots, name)).map((p) => ({ plugin: p.name, value: p.slots[name] }))
  return { host, names, has: (name) => names.includes(name), slot, keys, moved, blocks, arrange: (now) => arrange(blocks, { can: host.can?.bind(host), ...now }) }
}
