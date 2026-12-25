import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { arrange, checkPlugin, createKit, definePlugin, PROTOCOL } from './index.js'

const kit = (...plugins) => createKit({ host: {}, plugins: plugins.map(definePlugin) })

test('菜单合到一起', () => {
  const got = kit({ name: 'a', protocol: '0.1', menus: [{ path: '/a' }] }, { name: 'b', menus: [{ path: '/b' }] })
  assert.deepEqual(got.menus.map(m => m.path), ['/a', '/b'])
  assert.ok(got.has('a') && !got.has('c'))
})
test('装得不对就报错', () => {
  for (const bad of [{ name: 'a', protocol: '0.2' }, { name: 'a', protocol: '1.0' }, { name: 'a', protocol: 'x' }, { name: 'a', requires: ['b'] }, {}]) assert.throws(() => kit(bad))
  assert.throws(() => kit({ name: 'a' }, { name: 'a' }), /两次/)
})
test('公共位置、快捷键和旧地址', () => {
  const got = kit({ name: 'a', slots: { 'site.home': 1 }, keys: { n: { title: '新建' } }, moved: { '/old': '/a' } }, { name: 'b', slots: { 'site.home': 2 } })
  assert.deepEqual(got.slot('site.home'), [{ plugin: 'a', value: 1 }, { plugin: 'b', value: 2 }])
  assert.deepEqual([got.slot('toString'), got.keys, got.moved], [[], [{ key: 'n', plugin: 'a', title: '新建' }], { '/old': '/a' }])
  assert.throws(() => kit({ name: 'a', keys: { n: {} } }, { name: 'b', keys: { n: {} } }), /快捷键 n/)
  assert.throws(() => kit({ name: 'a', menus: [{ path: '/a' }], moved: { '/a': '/b' } }), /还有页面在用/)
})
test('没用 definePlugin 的老插件照样能装', () => {
  assert.deepEqual(createKit({ host: {}, plugins: [{ name: 'a', requires: [], menus: [] }] }).slot('site.home'), [])
})
test('前后端的协议版本一样', () => {
  const py = readFileSync(new URL('../eavekit/protocol.py', import.meta.url), 'utf8').match(/PROTOCOL = \((\d+), (\d+)\)/)
  assert.deepEqual(PROTOCOL, [Number(py[1]), Number(py[2])])
})

const block = (more = {}) => ({ id: 'x', title: '一块', component: {}, fits: ['notice', 'side'], ...more })
const one = (more, now) => kit({ name: 'a', blocks: [block(more)] }).arrange(now)[0]

test('块：照建议放，没有那个位置就退到别的适配过的', () => {
  assert.deepEqual([one({}, { places: ['notice', 'side'] }).places, one({}, { places: ['notice', 'side'] }).why], [['notice'], 'suggested'])
  assert.deepEqual(one({ at: ['side'] }, { places: ['notice', 'side'] }).places, ['side'])
  assert.deepEqual(one({ fits: ['posts.start', 'data.start'], at: ['posts.start', 'data.start'] }, { places: ['posts.start', 'data.start'] }).places, ['posts.start', 'data.start'])
  assert.deepEqual([one({}, { places: ['side'] }).places, one({}, { places: ['side'] }).why], [['side'], 'fallback'])
  assert.deepEqual(one({ fits: ['side', 'page'] }).places, ['page']) // 每个站点都有单独一页
  assert.deepEqual([one({}).places, one({}).why], [[], 'nowhere'])
})
test('块：站长挪、关、强制', () => {
  const places = ['notice', 'side', 'top'], now = (move, more) => one({}, { places, moves: { 'a.x': move }, ...more })
  assert.deepEqual([now({ at: 'side' }).places, now({ at: 'side' }).forced], [['side'], false])
  assert.deepEqual([now({ off: true }).places, now({ off: true }).why], [[], 'off'])
  assert.deepEqual([now({ at: 'top' }).places, now({ at: 'top' }).why], [['notice'], 'fallback']) // 没说强制就不放
  const forced = now({ at: 'top', force: true })
  assert.deepEqual([forced.places, forced.forced], [['top'], true])
  const back = now({ at: 'top', force: true }, { broken: ['a.x@top'] })
  assert.deepEqual([back.places, back.failed, back.forced], [['notice'], true, false])
  assert.deepEqual(now({ at: 'side' }, { broken: ['a.x@side'] }).places, ['side']) // 适配过的坏了留在原处，站点说一声
  assert.equal(one({ fits: ['notice', 'top'] }, { places, moves: { 'a.x': { at: 'top', force: true } }, broken: ['a.x@top'] }).forced, false) // 更新后适配了
  assert.deepEqual(now({ at: 'side', off: true }, { fixed: ['a.x'] }).places, ['notice'])
})
test('块：权限、停用的插件和先后', () => {
  assert.deepEqual(arrange([{ ...block(), key: 'a.x', plugin: 'a', at: ['side'], order: 1, perm: 'a:see' }], { places: ['side'], moves: { 'a.x': { at: 'top', force: true } }, can: () => false }), [])
  const got = kit({ name: 'a', blocks: [block(), block({ id: 'y' }), block({ id: 'z', order: 10 })] }, { name: 'b', blocks: [block()] })
  const keys = now => got.arrange({ places: ['notice'], ...now }).map(x => x.block.key)
  assert.deepEqual(keys(), ['a.z', 'a.x', 'a.y', 'b.x'])
  assert.deepEqual(keys({ moves: { 'b.x': { order: 1 } }, on: n => n === 'b' || n === 'a' }), ['b.x', 'a.z', 'a.x', 'a.y'])
  assert.deepEqual(keys({ on: n => n !== 'a' }), ['b.x'])
  const host = { may: 'a:see', can(p) { return p === this.may } }
  assert.equal(createKit({ host, plugins: [definePlugin({ name: 'a', blocks: [block({ perm: 'a:see' })] })] }).arrange().length, 1)
})
test('块：老插件的页面也算一块，同一个地址不出现两次', () => {
  const got = kit({ name: 'a', menus: [{ path: '/a', title: '老的', component: {} }] }, { name: 'b', menus: [{ path: '/b', title: '新的', component: {} }], blocks: [{ id: 'all', path: '/b', fits: ['page', 'side'] }] })
  assert.deepEqual(got.arrange().map(x => [x.block.key, x.block.title, x.places, x.block.old]), [['a:/a', '老的', ['page'], true], ['b:/b', '新的', ['page'], false]])
  assert.equal(got.menus.length, 2) // 不认识块的站点照样看得到
  assert.deepEqual(got.arrange({ places: ['side'], moves: { 'a:/a': { at: 'side', force: true } } })[0].places, ['side'])
})
test('块：强制挪过的老插件，更新后适配了，提醒没了，位置还在', () => {
  const menus = [{ path: '/a', title: '便签', component: {} }], now = { places: ['side'], moves: { 'a:/a': { at: 'side', force: true } } }
  const see = blocks => { const [x] = kit({ name: 'a', menus, blocks }).arrange(now); return [x.places, x.forced] }
  assert.deepEqual([see(), see([{ id: 'all', path: '/a', fits: ['page', 'side'] }])], [[['side'], true], [['side'], false]])
})
test('块：写错了启动时报错', () => {
  for (const [bad, why] of [[{ fits: [] }, /fits/], [{ at: ['top'] }, /没有适配/], [{ id: 'X-1' }, /id/], [{ component: null }, /component/], [{ order: 'x' }, /order/]]) assert.throws(() => kit({ name: 'a', blocks: [block(bad)] }), why)
  assert.throws(() => kit({ name: 'a', blocks: [block(), block()] }), /两块/)
})

test('块：不认识的位置当没写，strict 时才报错', (t) => {
  const warn = t.mock.method(console, 'warn', () => {})
  const got = kit({ name: 'a', blocks: [block({ fits: ['later', 'side'], at: ['later'] }), block({ id: 'gone', fits: ['later'] })] })
  assert.deepEqual(got.blocks.map((b) => [b.fits, b.at]), [[['side'], ['side']], [[], []]])
  assert.equal(got.arrange({ places: ['side'] }).find((x) => x.block.id === 'gone').why, 'nowhere')
  assert.match(warn.mock.calls[0].arguments[0], /later/)
  assert.throws(() => checkPlugin({ name: 'a', blocks: [block({ fits: ['sied'] })] }, { strict: true }), /sied/)
  assert.throws(() => createKit({ host: {}, plugins: [definePlugin({ name: 'a', blocks: [block({ fits: ['sied'] })] })], strict: true }), /sied/)
})

test('块：能单独一页又没写地址的，地址是 /插件名/id，名字不变', () => {
  const [b] = kit({ name: 'a', blocks: [block({ id: 'few', fits: ['side', 'page'] })] }).blocks
  assert.deepEqual([b.path, b.key], ['/a/few', 'a.few'])
  assert.equal(kit({ name: 'a', blocks: [block({ fits: ['side'] })] }).blocks[0].path, undefined)
  assert.throws(() => kit({ name: 'a', menus: [{ path: '/a/few' }], blocks: [block({ id: 'few', fits: ['page'] })] }), /没写 path/)
})
