import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { arrange, checkPlugin, createKit, definePlugin, PROTOCOL } from './index.js'

const kit = (...plugins) => createKit({ host: {}, plugins: plugins.map((p) => definePlugin({ protocol: '0.1', ...p })) })
const page = (path, more) => ({ id: 'page', title: '页', component: {}, path, fits: ['page'], ...more })

test('装得不对就报错', () => {
  for (const bad of [{ name: 'a', protocol: '0.2' }, { name: 'a', protocol: '1.0' }, { name: 'a', protocol: 'x' }, {}]) assert.throws(() => kit(bad))
  assert.throws(() => kit({ name: 'a' }, { name: 'a' }), /两次/)
})
test('公共位置、快捷键和旧地址', () => {
  const got = kit({ name: 'a', slots: { 'site.home': 1 }, keys: { n: { title: '新建' } }, moved: { '/old': '/a' } }, { name: 'b', slots: { 'site.home': 2 } })
  assert.deepEqual(got.slot('site.home'), [{ plugin: 'a', value: 1 }, { plugin: 'b', value: 2 }])
  assert.deepEqual([got.slot('toString'), got.keys, got.moved], [[], [{ key: 'n', plugin: 'a', title: '新建' }], { '/old': '/a' }])
  assert.throws(() => kit({ name: 'a', keys: { n: {} } }, { name: 'b', keys: { n: {} } }), /快捷键 n/)
  assert.throws(() => kit({ name: 'a', blocks: [page('/a')], moved: { '/a': '/b' } }), /还有页面在用/)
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
  assert.equal(createKit({ host, plugins: [definePlugin({ name: 'a', protocol: '0.1', blocks: [block({ perm: 'a:see' })] })] }).arrange().length, 1)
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
  assert.throws(() => checkPlugin(definePlugin({ name: 'a', protocol: '0.1', blocks: [block({ fits: ['sied'] })] }), { strict: true }), /sied/)
  assert.throws(() => createKit({ host: {}, plugins: [definePlugin({ name: 'a', protocol: '0.1', blocks: [block({ fits: ['sied'] })] })], strict: true }), /sied/)
})

test('块：能单独一页又没写地址的，地址是 /插件名/id，名字不变', () => {
  const [b] = kit({ name: 'a', blocks: [block({ id: 'few', fits: ['side', 'page'] })] }).blocks
  assert.deepEqual([b.path, b.key], ['/a/few', 'a.few'])
  assert.equal(kit({ name: 'a', blocks: [block({ fits: ['side'] })] }).blocks[0].path, undefined)
  assert.throws(() => kit({ name: 'a', blocks: [page('/a/few'), block({ id: 'few', fits: ['page'] })] }), /都用了地址 \/a\/few/)
})

test('整页也是一块：装了谁、两页不能同一个地址', () => {
  const got = kit({ name: 'a', blocks: [page('/a')] }, { name: 'b', blocks: [page('/b')] })
  assert.deepEqual(got.arrange().map((x) => [x.block.key, x.block.path, x.places]), [['a:/a', '/a', ['page']], ['b:/b', '/b', ['page']]])
  assert.ok(got.has('a') && !got.has('c'))
  assert.throws(() => kit({ name: 'a', blocks: [page('/a')] }, { name: 'b', blocks: [page('/a')] }), /a 和 b 的页面都用了地址 \/a/)
})

test('老写法不收，说清改成什么', () => {
  assert.throws(() => kit({ name: 'a', menus: [] }), /还写着 menus.*blocks/)
  assert.throws(() => kit({ name: 'a', requires: [] }), /还写着 requires.*depends/)
  assert.throws(() => definePlugin({ name: 'a' }), /没写 protocol.*0\.1/)
  assert.throws(() => createKit({ host: {}, plugins: [{ name: 'a', protocol: '0.1' }] }), /definePlugin/)
  assert.throws(() => checkPlugin({ name: 'a', protocol: '0.1', blocks: [], menus: [] }), /还写着 menus/)
})

// 站长挪过的位置按块的键存在库里。以前 menus 里一页的键是「插件名:地址」，换成 blocks 以后还得是它
test('以前挪过的一页，换成 blocks 以后还在那里', () => {
  const stored = { 'notes:/notes': { at: 'side', force: true, order: 3 }, 'mail:/mail': { off: true } }
  const see = (fits) => kit({ name: 'notes', blocks: [page('/notes', { fits })] }, { name: 'mail', blocks: [page('/mail')] }).arrange({ places: ['side'], moves: stored })
  const [notes, mail] = see(['page'])
  assert.deepEqual([notes.block.key, notes.places, notes.forced, mail.places, mail.why], ['notes:/notes', ['side'], true, [], 'off'])
  assert.deepEqual([see(['page', 'side'])[0].places, see(['page', 'side'])[0].forced], [['side'], false]) // 后来适配了，提醒没了，位置还在
})
