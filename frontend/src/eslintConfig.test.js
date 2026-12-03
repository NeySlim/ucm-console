// @vitest-environment node
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import { ESLint } from 'eslint'

const frontend = fileURLToPath(new URL('..', import.meta.url))

async function ruleIds(code) {
  const eslint = new ESLint({ cwd: frontend, overrideConfigFile: path.join(frontend, 'eslint.config.js') })
  const [result] = await eslint.lintText(code, { filePath: path.join(frontend, 'src', 'Probe.jsx') })
  return result.messages.map((m) => m.ruleId)
}

describe('eslint configuration of the repository', () => {
  it('reports a hook called in a condition', async () => {
    const ids = await ruleIds(`
import { useState } from 'react'
export function Probe({ open }) {
  if (open) {
    const [value] = useState(1)
    return <p>{value}</p>
  }
  return null
}
`)
    expect(ids).toContain('react-hooks/rules-of-hooks')
  })

  it('reports state set in an effect', async () => {
    const ids = await ruleIds(`
import { useEffect, useState } from 'react'
export function Probe({ value }) {
  const [copy, setCopy] = useState(value)
  useEffect(() => {
    setCopy(value)
  }, [value])
  return <p>{copy}</p>
}
`)
    expect(ids).toContain('react-hooks/set-state-in-effect')
  })
})
