import { render, screen } from '@testing-library/react'
import RailFoot from './RailFoot.jsx'

const NOW = Date.parse('2026-12-03T10:00:00Z')
const at = (seconds) => new Date(NOW - seconds * 1000).toISOString()

describe('RailFoot', () => {
  it('shows running, late and stopped', () => {
    const { container, rerender } = render(
      <RailFoot collector={{ state: 'running', last_round_at: at(12), period_seconds: 60 }} now={NOW} version="0.3" />,
    )
    expect(screen.getByText('Collector running')).toBeInTheDocument()
    expect([...container.querySelectorAll('.keep')].map((n) => n.textContent)).toEqual(['Last round 12 s ago', 'every 60 s'])
    expect(container.textContent).toContain('Last round 12 s ago · every 60 s')
    expect(screen.getByText('UCM Console 0.3')).toBeInTheDocument()
    expect(container.querySelector('[data-collector="running"] .led')).not.toHaveClass('warn', 'bad')

    rerender(<RailFoot collector={{ state: 'late', last_round_at: at(300), period_seconds: 60 }} now={NOW} version="0.3" />)
    expect(screen.getByText('Collector late: last round 5 min ago')).toBeInTheDocument()
    expect(screen.queryByText('Collector running')).toBeNull()
    expect(container.querySelector('[data-collector="late"] .led')).toHaveClass('warn')

    rerender(<RailFoot collector={{ state: 'stopped', last_round_at: at(7200), period_seconds: 60 }} now={NOW} version="0.3" />)
    expect(screen.getByText('Collector stopped')).toBeInTheDocument()
    expect(screen.getByText('Last round 2 h ago')).toBeInTheDocument()
    expect(container.querySelector('[data-collector="stopped"] .led')).toHaveClass('bad')
    expect(container.textContent).not.toMatch(/holds no instance secret/)

    rerender(<RailFoot collector={null} now={NOW} version="0.3" />)
    expect(container.textContent).toBe('UCM Console 0.3')
  })
})
