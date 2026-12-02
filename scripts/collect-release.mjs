import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

const output = resolve('release')
const manifests = []
mkdirSync(output, { recursive: true })
for (const [platform, expected] of [
  ['windows-x64', ['todo-widget.exe', 'Todo-Widget-x64-setup.exe']],
  ['linux-x64', ['Todo-Widget-amd64.deb', 'Todo-Widget-x86_64.AppImage']],
]) {
  const source = resolve('collected', platform)
  const lines = readFileSync(resolve(source, 'SHA256SUMS.txt'), 'utf8').trim().split('\n')
  assert.equal(lines.length, expected.length)
  const found = new Set()
  for (const line of lines) {
    const match = /^([0-9a-f]{64})  (.+)$/.exec(line.trim())
    assert.ok(match && expected.includes(match[2]) && !found.has(match[2]), 'Unexpected release asset')
    const [, hash, name] = match
    assert.equal(createHash('sha256').update(readFileSync(resolve(source, name))).digest('hex'), hash)
    found.add(name)
    copyFileSync(resolve(source, name), resolve(output, name))
    manifests.push(`${hash}  ${name}`)
  }
}
writeFileSync(resolve(output, 'SHA256SUMS.txt'), `${manifests.join('\n')}\n`)
console.log('Verified and collected Windows and Linux release assets')
