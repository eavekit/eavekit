// 多语言的前端一半，和后端的 eavekit/i18n.py 同一种文件、同一种写法（ICU MessageFormat 的一部分），规矩见协议第 10 节。不要 Vue，也不引别的包。
//
//   import { createT } from 'eavekit-web/i18n.js'
//   import zh from './locales/zh-CN.json' with { type: 'json' }
//   import en from './locales/en.json' with { type: 'json' }
//   const t = createT({ 'zh-CN': zh, en }, () => host.lang)
//   t('files.count', { n: 3 })

export const SOURCE = 'zh-CN' // 一定有的那一种，别的语言缺了就用它
const COUNTS = ['zero', 'one', 'two', 'few', 'many', 'other']
const base = (lang) => lang.split('-')[0].toLowerCase()

/** have 里最接近的一种：先找一样的，再找同一种语言的，没有就是空文字。 */
export const near = (lang, have) => have.find((x) => x.toLowerCase() === lang.toLowerCase()) ?? have.find((x) => base(x) === base(lang)) ?? ''

/** 照 Accept-Language 的写法选一种，也可以给 navigator.languages.join()。都没有就是 have 里第一种。 */
export function pick(asked, have) {
  const want = asked.split(',').map((part) => {
    const [tag, more] = part.trim().split(';'), q = /^\s*q=([01](?:\.\d{0,3})?)\s*$/.exec(more ?? '')
    return { tag: tag.trim(), q: q ? Number(q[1]) : more === undefined ? 1 : 0 }
  }).filter((x) => x.tag && x.q > 0).sort((a, b) => b.q - a.q)
  for (const { tag } of want) if (near(tag, have)) return near(tag, have)
  return have[0] ?? SOURCE
}

// 拆成文字和要填的地方：'文字' 或 { name, kind, cases }，name 是 # 时指外面那个 plural 的数
function parse(s) {
  let i = 0
  const take = (re) => { re.lastIndex = i; const m = re.exec(s); if (m) i = re.lastIndex; return m }
  const bad = (why) => { throw new Error(`“${s}”的格式不对：${why}`) }
  function parts(deep, counting) {
    const out = [], special = counting ? '{}#' : '{}'
    let said = ''
    const push = (x) => { if (said) out.push(said); said = ''; if (x) out.push(x) }
    while (i < s.length && !(s[i] === '}' && deep)) {
      const c = s[i], after = s[i + 1]
      if (c === "'" && after === "'") { said += "'"; i += 2 }
      else if (c === "'" && after && special.includes(after)) { // 引起来的照原样，里面两个单引号算一个
        for (i++; i < s.length && (s[i] !== "'" || s[i + 1] === "'"); i += s[i] === "'" ? 2 : 1) said += s[i]
        if (i >= s.length) bad('单引号没有成对')
        i++
      } else if (c === '{') { i++; push(arg(counting)) }
      else if (c === '#' && counting) { i++; push({ name: '#' }) }
      else if (c === '}') bad('多了一个 }')
      else { said += c; i++ }
    }
    if (deep && i >= s.length) bad('少了一个 }')
    push()
    return out
  }
  function arg(counting) {
    const named = take(/\s*([A-Za-z_]\w*)\s*([,}])/y) ?? bad('{ 后面要写参数名'), name = named[1]
    if (named[2] === '}') return { name }
    const typed = take(/\s*(number|plural|select)\s*([,}])/y) ?? bad(`${name} 的类型只能是 number、plural、select`), kind = typed[1]
    if ((kind === 'number') !== (typed[2] === '}')) bad(`${name} 的 ${kind} 写法不对`)
    if (kind === 'number') return { name, kind }
    const cases = new Map()
    for (let m; (m = take(/\s*(=\d+|[\p{L}\p{N}_]+)\s*\{/uy)); i++) {
      if (cases.has(m[1])) bad(`${name} 的 ${m[1]} 写了两次`)
      if (kind === 'plural' && m[1][0] !== '=' && !COUNTS.includes(m[1])) bad(`${name} 的 ${m[1]} 不是复数的写法`)
      cases.set(m[1], parts(true, counting || kind === 'plural'))
    }
    if (!take(/\s*\}/y)) bad(`${name} 的 ${kind} 没有写完`)
    if (!cases.has('other')) bad(`${name} 的 ${kind} 要有 other`)
    return { name, kind, cases }
  }
  return parts(false, false)
}

const parsed = new Map(), plurals = new Map(), numbers = new Map()
const keep = (map, key, make) => { if (!map.has(key)) map.set(key, make()); return map.get(key) }

/** 把参数填进一条文字。少给的参数原样留着 {名字}，格式写错了抛错。 */
export function render(text, lang = SOURCE, args = {}) {
  const value = (name) => {
    const got = Object.hasOwn(args, name) ? args[name] : `{${name}}`
    return Array.isArray(got) ? got.join(base(lang) === 'zh' ? '、' : ', ') : got // 几个名字
  }
  const number = (n) => typeof n === 'number' ? keep(numbers, lang, () => new Intl.NumberFormat(lang)).format(n) : String(n)
  const say = (all, count) => all.map((x) => {
    if (typeof x === 'string') return x
    if (x.name === '#') return number(count)
    const got = value(x.name)
    if (x.kind === 'number') return number(got)
    if (x.kind === 'select') return say(x.cases.get(String(got)) ?? x.cases.get('other'), count)
    if (x.kind !== 'plural') return String(got)
    const which = typeof got === 'number' ? keep(plurals, lang, () => new Intl.PluralRules(lang)).select(got) : 'other'
    return say(x.cases.get(`=${got}`) ?? x.cases.get(which) ?? x.cases.get('other'), got)
  }).join('')
  return say(keep(parsed, text, () => parse(text)))
}

/** 公用位置给人看的名字，中文的是 index.js 的 PLACES。 */
export const PLACES_EN = {
  page: 'Page', side: 'Sidebar', dialog: 'Dialog', home: 'Home', top: 'Top bar', settings: 'Settings', notice: 'Site notice'
}

/** 取文字的函数，检查工具按 t 这个名字找，不要改叫别的。catalogs 是 { 语言: { 键: 文字 } }，lang 是现在的语言，或者给出它的函数。
 *
 * 每次用时才看语言，所以站点换了 host.lang，页面重画就是新的。没有翻译的用中文，中文也没有的显示键。 */
export function createT(catalogs, lang = SOURCE) {
  if (!catalogs[SOURCE]) throw new Error(`createT 要有 ${SOURCE}`)
  const have = Object.keys(catalogs)
  return (key, args) => {
    const want = near((typeof lang === 'function' ? lang() : lang) || SOURCE, have)
    for (const one of [want, SOURCE]) {
      const text = catalogs[one]?.[key]
      if (text === undefined) continue
      try { return render(text, one, args) } catch (e) { console.warn(e.message); return text }
    }
    console.warn(`${SOURCE} 里没有 ${key}`)
    return key
  }
}
