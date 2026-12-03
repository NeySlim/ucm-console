// @vitest-environment node
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync, mkdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { checkI18n } from './check-i18n.mjs'

const root = fileURLToPath(new URL('..', import.meta.url))
const real = { localesDir: path.join(root, 'src/i18n/locales'), srcDir: path.join(root, 'src') }
let work

// A copy of the repository's strings and code, to break one thing at a time
function copy() {
  work = mkdtempSync(path.join(tmpdir(), 'check-i18n-'))
  const localesDir = path.join(work, 'src/i18n/locales')
  cpSync(real.srcDir, path.join(work, 'src'), { recursive: true })
  return { localesDir, srcDir: path.join(work, 'src') }
}
const edit = (file, fn) => writeFileSync(file, JSON.stringify(fn(JSON.parse(readFileSync(file, 'utf8'))), null, 2))

afterEach(() => {
  if (work) rmSync(work, { recursive: true, force: true })
  work = null
})

describe('check-i18n', () => {
  it('passes on the repository strings', () => {
    expect(checkI18n(real)).toEqual([])
  })

  it('fails on a missing French key', () => {
    const dirs = copy()
    edit(path.join(dirs.localesDir, 'fr/shell.json'), (s) => {
      delete s.nav.backups
      return s
    })
    expect(checkI18n(dirs)).toEqual(['fr: missing shell:nav.backups'])
  })

  it('fails on an em dash', () => {
    const dirs = copy()
    edit(path.join(dirs.localesDir, 'en/common.json'), (s) => ({ ...s, loading: 'Loading — please wait' }))
    expect(checkI18n(dirs)).toEqual(['en/common.json: loading holds an em dash'])
  })

  it('fails on a dead key and on a key used without a text', () => {
    const dirs = copy()
    edit(path.join(dirs.localesDir, 'en/shell.json'), (s) => ({ ...s, unused: 'Nobody reads me' }))
    edit(path.join(dirs.localesDir, 'fr/shell.json'), (s) => ({ ...s, unused: 'Personne' }))
    mkdirSync(path.join(dirs.srcDir, 'probe'))
    writeFileSync(path.join(dirs.srcDir, 'probe/Probe.jsx'), "export const x = (t) => t('shell:notWritten')\n")
    expect(checkI18n(dirs).sort()).toEqual(['en: shell:unused is never used', 'probe/Probe.jsx: shell:notWritten is used but has no English text'])
  })
})
