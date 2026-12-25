// 插件的前端交给这里的 eavekit-web 认一遍。插件自己的测试里 eavekit-web 是替身，写法旧了也照样过。
// node tools/front.mjs 插件的web文件夹 装了vue的文件夹
import { existsSync } from 'node:fs'
import { register } from 'node:module'
import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'

const [web, vue] = process.argv.slice(2).map(x => resolve(x))
const here = new URL('../web/', import.meta.url).href
const hook = `export const resolve = (name, at, next) =>
  name === 'eavekit-web' || name.startsWith('eavekit-web/') ? next(${JSON.stringify(here)} + (name.slice(12) || 'index.js'), at)
  : name === 'vue' || name.startsWith('@vue/') ? next(name, { ...at, parentURL: ${JSON.stringify(pathToFileURL(vue + '/x.js').href)} }) : next(name, at)`
register(`data:text/javascript,${encodeURIComponent(hook)}`)

const { createKit } = await import(`${here}index.js`)
const load = async file => existsSync(`${web}/${file}`) ? import(pathToFileURL(`${web}/${file}`).href) : {}
// 站点给的东西一概说有，请求一直不回
const host = new Proxy(() => {}, { get: (_, k) => k === 'then' || typeof k === 'symbol' ? undefined : host, apply: () => new Promise(() => {}) })
const lists = Object.entries({ ...await load('index.js'), ...await load('plugin.js') }).filter(([k]) => k.endsWith('Plugin'))
const page = (await load('page.js')).default
if (!lists.length && !page) throw new Error('没有导出「名字Plugin」，也没有 page.js')
for (const [, make] of lists) createKit({ host, plugins: [make()] })
if (page) createKit({ host, plugins: [page(host)] })
console.log(`pass ${lists.length + (page ? 1 : 0)}`)
process.exit(0) // 有的插件一开就定时，不等它
