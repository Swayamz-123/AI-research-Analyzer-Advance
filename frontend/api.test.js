import { test } from 'node:test'
import assert from 'node:assert/strict'
import {processTopic, queryRAG} from './src/api.js'

test('shows safe server detail', async () => {
  globalThis.fetch = async () => Response.json({detail:'Session expired'}, {status:404})
  await assert.rejects(queryRAG('abc','why'), /Session expired/)
})
test('non JSON failure', async () => {
  globalThis.fetch = async () => new Response('internal', {status:502})
  await assert.rejects(processTopic('ai'), /Request failed/)
})
test('offline', async () => {
  globalThis.fetch = async () => { throw new TypeError() }
  await assert.rejects(processTopic('ai'), /Cannot reach/)
})

test('topic timeout during response parsing warns against duplicate work', async t => {
  t.mock.timers.enable({apis: ['setTimeout']})
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => {
      t.mock.timers.tick(240000)
      throw new Error('aborted')
    }
  })
  await assert.rejects(processTopic('ai'), /Wait before retrying/)
})
