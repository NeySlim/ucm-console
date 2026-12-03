import { screen } from '@testing-library/react'
import { renderWithSession } from '../../test-utils.jsx'
import Horizon from './Horizon.jsx'
import { EXPIRIES, NOW } from './testing.js'

describe('Horizon', () => {
  it('places marks by date and names them', () => {
    renderWithSession(<Horizon expiries={EXPIRIES} compact now={NOW} />)
    expect([...document.querySelectorAll('.hz-row .lab')].map((l) => l.textContent)).toEqual(['Authorities', 'Console keys', 'Instance TLS'])
    const marks = [...document.querySelectorAll('.hz-dot[href]')]
    expect(marks).toHaveLength(EXPIRIES.filter((e) => e.days <= 365).length)
    // a mark is a link, reached by the keyboard, named by its object, instance and date
    const key = screen.getByRole('link', { name: 'Console key · Client B · in 8 d' })
    expect(key).toHaveAttribute('href', '/instances/7')
    expect(key).toHaveAttribute('title', 'Console key · Client B · in 8 d')
    expect(Number.parseFloat(key.style.left)).toBeCloseTo((8 / 365) * 100, 3)
    expect(key).toHaveClass('bad')
    key.focus()
    expect(key).toHaveFocus()
    expect(key.closest('.hz-row')).toHaveAttribute('data-kind', 'console_key')
    const ca = screen.getByRole('link', { name: 'Certificate authority · Production PKI · in 74 d' })
    expect(ca).toHaveClass('warn')
    expect(ca.closest('.hz-row')).toHaveAttribute('data-kind', 'ca')
    expect(Number.parseFloat(ca.style.left)).toBeGreaterThan(Number.parseFloat(key.style.left))
    expect(screen.getByText('today')).toBeInTheDocument()
    expect(screen.getByText('within 30 days')).toBeInTheDocument()
    expect(screen.queryByText('Hover a mark for the object and its instance.')).toBeNull()
  })

  it('names the hover hint outside the overview', () => {
    renderWithSession(<Horizon expiries={[]} now={NOW} />)
    expect(screen.getByText('Hover a mark for the object and its instance.')).toBeInTheDocument()
  })
})
