import { screen, within } from '@testing-library/react'
import { renderWithSession } from '../../test-utils.jsx'
import Tiles from './Tiles.jsx'
import { OVERVIEW } from './testing.js'

const tileOf = (name) => screen.getByText(name).closest('.tile')

describe('Tiles', () => {
  it('renders the four MVP tiles', () => {
    renderWithSession(<Tiles tiles={OVERVIEW.tiles} answering={{ answering: 8, total: 12 }} versions={OVERVIEW.versions} />)
    const tiles = document.querySelectorAll('.tile')
    expect([...tiles].map((t) => t.querySelector('.k').textContent)).toEqual([
      'Instances answering', 'Authorities', 'Backups within objective', 'On the current release',
    ])
    // every figure is the server's: answering from the collector, the others from the tallies of the overview
    expect(within(tileOf('Instances answering')).getByText('4 to look at')).toBeInTheDocument()
    expect(tileOf('Instances answering').querySelector('.v')).toHaveTextContent('8 / 12')
    // the active CAs read, as the mockup and the reports count them, not the instances in order
    expect(tileOf('Authorities').querySelector('.v').textContent.trim()).toBe('17')
    // 4 unread and nothing found: "Not read", never "None expires within 90 days"
    expect(within(tileOf('Authorities')).getByText('Not read', { selector: 'span' })).toBeInTheDocument()
    expect(within(tileOf('Authorities')).queryByText('None expires within 90 days')).toBeNull()
    // the Backups page's denominator: the instances whose backup was read (4 of 12 unread)
    expect(tileOf('Backups within objective').querySelector('.v')).toHaveTextContent('6 / 8')
    expect(within(tileOf('Backups within objective')).getByText('Objective set per label')).toBeInTheDocument()
    // the server's one figure over the versions read at the last poll; the two not read are said apart
    expect(tileOf('On the current release').querySelector('.v')).toHaveTextContent('4 / 10')
    expect(within(tileOf('On the current release')).getByText('Current release: 3.5 · 2 not read')).toBeInTheDocument()
    expect([...tiles].map((t) => t.getAttribute('href'))).toEqual(['/instances', '/expiry', '/backups', '/versions'])
    // 4 of 12 unread authorities: never "In order"
    expect(tileOf('Authorities').querySelector('[data-verdict]')).toHaveAttribute('data-verdict', 'na')
  })

  it('counts the instances with a CA within 90 days from the server', () => {
    const tiles = { ...OVERVIEW.tiles, by_dimension: { ...OVERVIEW.tiles.by_dimension, expiry: { ok: 9, watch: 0, action: 3, unread: 0 } } }
    renderWithSession(<Tiles tiles={tiles} answering={{ answering: 12, total: 12 }} versions={{ current: {} }} />)
    expect(screen.getByText('3 instances with a CA expiring within 90 days')).toBeInTheDocument()
    expect(tileOf('Authorities').querySelector('[data-verdict]')).toHaveAttribute('data-verdict', 'bad')
    expect(screen.getByText('All answer')).toBeInTheDocument()
  })

  it('says none within 90 days only when every instance was read', () => {
    const tiles = { ...OVERVIEW.tiles, by_dimension: { ...OVERVIEW.tiles.by_dimension, expiry: { ok: 12, watch: 0, action: 0, unread: 0 } } }
    renderWithSession(<Tiles tiles={tiles} answering={{ answering: 12, total: 12 }} versions={{ current: {} }} />)
    expect(within(tileOf('Authorities')).getByText('None expires within 90 days')).toBeInTheDocument()
    expect(tileOf('Authorities').querySelector('[data-verdict]')).toHaveAttribute('data-verdict', 'ok')
  })

  it('a CA to watch beyond 90 days: amber glyph and a phrase that says so', () => {
    const tiles = { ...OVERVIEW.tiles, authorities: { active: 3, read: 2 }, by_dimension: { ...OVERVIEW.tiles.by_dimension, expiry: { ok: 0, watch: 2, action: 0, unread: 0 } } }
    renderWithSession(<Tiles tiles={tiles} answering={{ answering: 2, total: 2 }} versions={{ current: {} }} />)
    expect(tileOf('Authorities').querySelector('.v').textContent.trim()).toBe('3')
    expect(tileOf('Authorities').querySelector('[data-verdict]')).toHaveAttribute('data-verdict', 'warn')
    expect(within(tileOf('Authorities')).getByText('2 instances to watch')).toBeInTheDocument()
    expect(within(tileOf('Authorities')).queryByText('None expires within 90 days')).toBeNull()
  })

  it('no authority read: no figure, never in order', () => {
    const tiles = { ...OVERVIEW.tiles, authorities: { active: 0, read: 0 }, by_dimension: { ...OVERVIEW.tiles.by_dimension, expiry: { ok: 0, watch: 0, action: 0, unread: 2 } } }
    renderWithSession(<Tiles tiles={tiles} answering={{ answering: 0, total: 2 }} versions={{ current: {} }} />)
    expect(tileOf('Authorities').querySelector('.v').textContent.trim()).toBe('–')
    expect(tileOf('Authorities').querySelector('[data-verdict]')).toHaveAttribute('data-verdict', 'na')
  })

  it('the release tile says the current release alone when every version was read', () => {
    renderWithSession(<Tiles tiles={OVERVIEW.tiles} answering={{ answering: 2, total: 2 }} versions={{ ...OVERVIEW.versions, on_current: 2, read: 2, unread: 0 }} />)
    expect(tileOf('On the current release').querySelector('.v')).toHaveTextContent('2 / 2')
    expect(within(tileOf('On the current release')).getByText('Current release: 3.5')).toBeInTheDocument()
  })

  it('does not render live certificates or campaign', () => {
    renderWithSession(<Tiles tiles={OVERVIEW.tiles} answering={{ answering: 8, total: 12 }} versions={OVERVIEW.versions} />)
    expect(document.querySelectorAll('.tile')).toHaveLength(4)
    expect(screen.queryByText(/Live certificates/)).toBeNull()
    expect(screen.queryByText(/Campaign/)).toBeNull()
    expect(document.querySelector('.ph')).toBeNull()
  })
})
