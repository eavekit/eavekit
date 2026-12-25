import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { createKit, definePlugin, PROTOCOL } from './index.js'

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
test('前后端的协议版本一样', () => {
  const py = readFileSync(new URL('../eavekit/protocol.py', import.meta.url), 'utf8').match(/PROTOCOL = \((\d+), (\d+)\)/)
  assert.deepEqual(PROTOCOL, [Number(py[1]), Number(py[2])])
})
