import { render, screen, within } from '@testing-library/react'
import History from './History.jsx'
import { NOW, iso } from './testing.js'

describe('History', () => {
  it('rows and empty state', () => {
    const transitions = [
      { at: iso(26 * 60), from: 'up', to: 'down', cause: 'timeout' },
      { at: iso(2 * 86400), from: 'pending', to: 'up', cause: 'ok' },
    ]
    render(<History history={{ retention_days: 30, transitions }} now={NOW} />)
    const card = screen.getByRole('heading', { name: 'Last 30 days' }).closest('section')
    expect(within(card).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['When', 'From', 'To', 'Cause'])
    const rows = within(card).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(2)
    expect(within(rows[0]).getByText('26 min ago')).toBeInTheDocument()
    expect(within(rows[0]).getByText('Up')).toBeInTheDocument()
    expect(within(rows[0]).getByText('Unreachable')).toBeInTheDocument()
    expect(within(rows[0]).getByText('timeout')).toBeInTheDocument()
    expect(within(rows[1]).getByText('First poll pending')).toBeInTheDocument()

    document.body.innerHTML = ''
    render(<History history={{ retention_days: 30, transitions: [] }} now={NOW} />)
    const empty = screen.getByRole('heading', { name: 'Last 30 days' }).closest('section')
    expect(within(empty).getByText('No change in 30 days.')).toBeInTheDocument()
    expect(empty.querySelector('table')).toBeNull()
  })
})
