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
    // a list as the mockup's: glyph of the new state, phrase, age; no table of four columns
    expect(card.querySelector('table')).toBeNull()
    const rows = [...card.querySelectorAll('li')]
    expect(rows).toHaveLength(2)
    // the glyph's accessible name is the state reached, not a verdict
    expect(within(rows[0]).getByRole('img', { name: 'Unreachable' })).toBeInTheDocument()
    expect(within(rows[0]).getByText('Up → Unreachable')).toBeInTheDocument()
    expect(rows[0].lastElementChild).toHaveTextContent('26 min ago')
    // the cause reads as a phrase, never the raw code
    expect(within(rows[0]).getByText('No answer in time')).toBeInTheDocument()
    expect(within(rows[0]).queryByText('timeout')).toBeNull()
    expect(within(rows[1]).getByText('Answered, all checks pass')).toBeInTheDocument()
    expect(within(rows[1]).getByText('First poll pending → Up')).toBeInTheDocument()
    expect(within(rows[1]).getByRole('img', { name: 'Up' })).toBeInTheDocument()

    document.body.innerHTML = ''
    render(<History history={{ retention_days: 30, transitions: [{ at: iso(60), from: 'up', to: 'degraded', cause: 'nodeLate' }, { at: iso(120), from: 'up', to: 'down', cause: 'somethingNew' }] }} now={NOW} />)
    expect(screen.getByText('A node stopped answering')).toBeInTheDocument()
    // a code this interface does not know: a phrase that shows the code
    expect(screen.getByText('Other cause (somethingNew)')).not.toHaveAttribute('title')

    // an untyped refusal (403) reads as such; an answer outside the contract keeps its phrase
    document.body.innerHTML = ''
    render(<History history={{ retention_days: 30, transitions: [{ at: iso(60), from: 'up', to: 'auth_failed', cause: 'invalid' }, { at: iso(120), from: 'pending', to: 'down', cause: 'invalid' }] }} now={NOW} />)
    expect(screen.getByText('Request refused (403)')).toBeInTheDocument()
    expect(screen.getByText('Answer outside the state contract')).toBeInTheDocument()

    document.body.innerHTML = ''
    render(<History history={{ retention_days: 30, transitions: [] }} now={NOW} />)
    const empty = screen.getByRole('heading', { name: 'Last 30 days' }).closest('section')
    expect(within(empty).getByText('No change in 30 days.')).toBeInTheDocument()
    expect(empty.querySelector('table')).toBeNull()
  })
})
