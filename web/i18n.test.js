import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { PLACES, createKit, definePlugin } from './index.js'
import { PLACES_EN, createT, pick, render } from './i18n.js'

const cases = JSON.parse(readFileSync(new URL('../tests/i18n-cases.json', import.meta.url), 'utf8')) // 和后端同一份

test('和后端写出来的一样', () => {
  for (const [text, lang, args, want] of cases.render) assert.equal(render(text, lang, args), want, text)
  for (const text of cases.bad) assert.throws(() => render(text), /格式不对/, text)
  for (const [asked, have, want] of cases.pick) assert.equal(pick(asked, have), want, asked)
})

test('换了语言再取就是新的，缺翻译用中文', () => {
  let lang = 'zh-CN'
  const t = createT({ 'zh-CN': { hi: '你好，{name}', only: '只有中文' }, en: { hi: 'Hello, {name}' } }, () => lang)
  assert.equal(t('hi', { name: '林' }), '你好，林')
  lang = 'en-GB'
  assert.equal(t('hi', { name: 'Lin' }), 'Hello, Lin')
  assert.equal(t('only'), '只有中文')
  assert.equal(t('none'), 'none')
  lang = 'fr'
  assert.equal(t('only'), '只有中文')
  lang = undefined // 老站点没有 host.lang
  assert.equal(t('only'), '只有中文')
  assert.throws(() => createT({ en: {} }), /zh-CN/)
})

test('公用位置都有英文名', () => assert.deepEqual(Object.keys(PLACES_EN), Object.keys(PLACES)))

test('块的名字跟着语言走', () => {
  let lang = 'zh-CN'
  const t = createT({ 'zh-CN': { page: '便签' }, en: { page: 'Notes' } }, () => lang)
  const plugin = definePlugin({ name: 'notes', protocol: '0.1', blocks: [{ id: 'main', title: '便签', label: () => t('page'), component: {}, fits: ['page'] }] })
  const kit = createKit({ host: {}, plugins: [plugin] }), [block] = kit.blocks
  assert.equal(block.title, '便签')
  lang = 'en'
  assert.equal(block.title, 'Notes')
  assert.equal(kit.arrange({}).at(0).block.title, 'Notes')
})
