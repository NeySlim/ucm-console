import { screen, within } from '@testing-library/react'
import { renderWithSession } from '../../test-utils.jsx'
import Matrix from './Matrix.jsx'
import { NOW, OVERVIEW } from './testing.js'

const show = () => renderWithSession(<Matrix dimensions={OVERVIEW.dimensions} rows={OVERVIEW.matrix} now={NOW} />)
const rowOf = (name) => screen.getByRole('link', { name }).closest('tr')

describe('Matrix', () => {
  it('six columns without revocation', () => {
    show()
    const heads = screen.getAllByRole('columnheader').map((h) => h.textContent)
    expect(heads).toEqual(['Instance', 'Availability', 'Expiry', 'Backup', 'Version', 'Compliance', 'Console link'])
    expect(screen.queryByText('Revocation')).toBeNull()
    // grouped as the instance list groups them: translated env value, in the list's order
    expect([...document.querySelectorAll('tr.grp')].map((g) => g.textContent)).toEqual(['Production · 8', 'Staging · 1', 'Lab · 2', 'Edge · 1'])
  })

  it('groups read in French as in the list', async () => {
    const { default: i18n } = await import('../../i18n/index.js')
    await i18n.changeLanguage('fr')
    show()
    expect([...document.querySelectorAll('tr.grp')].map((g) => g.textContent)).toEqual(['Production · 8', 'Préproduction · 1', 'Laboratoire · 2', 'Périphérie · 1'])
  })

  it('not read is drawn as not read', () => {
    show()
    let unread = 0
    for (const row of OVERVIEW.matrix) {
      const tr = rowOf(row.name)
      for (const d of OVERVIEW.dimensions) {
        const mark = tr.querySelector(`[data-dimension="${d}"] [data-verdict]`)
        if (row.dimensions[d].verdict === 'unread') {
          unread += 1
          expect(mark, `${row.name} ${d}`).toHaveAttribute('data-verdict', 'na')
        }
      }
    }
    expect(unread).toBeGreaterThan(0)
    const edge = rowOf('Edge container')
    expect(within(edge).getByRole('img', { name: 'Expiry: Not read' })).toBeInTheDocument()
    expect(within(edge).getByRole('img', { name: 'Availability: No answer for 1 min' })).toHaveAttribute('data-verdict', 'bad')
    expect(within(rowOf('Client A')).getByRole('img', { name: 'Availability: The pinned key no longer matches, polling suspended' })).toHaveAttribute('data-verdict', 'na')
    // nothing asked, nothing judged: FIPS not requested is neutral, never "In order"
    expect(within(rowOf('Production PKI')).getByRole('img', { name: 'Compliance: FIPS mode not requested' })).toHaveAttribute('data-verdict', 'na')
    expect(within(rowOf('Client B')).getByRole('img', { name: 'Compliance: Conforms, FIPS mode active' })).toHaveAttribute('data-verdict', 'ok')
  })

  it('cell opens the fleet view of its dimension', () => {
    show()
    const prod = rowOf('Production PKI')
    expect(within(prod).getByRole('link', { name: 'Production PKI' })).toHaveAttribute('href', '/instances/1')
    const href = (d) => prod.querySelector(`[data-dimension="${d}"]`).getAttribute('href')
    expect(OVERVIEW.dimensions.map(href)).toEqual(['/instances/1', '/expiry', '/backups', '/versions', '/instances/1', '/instances/1'])
    expect(within(prod).getByRole('link', { name: 'Backup: Newest archive 5 h ago' })).toHaveAttribute('href', '/backups')
  })
})
