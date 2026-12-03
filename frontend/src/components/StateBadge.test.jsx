import { render } from '@testing-library/react'
import StateBadge from './StateBadge.jsx'

const CASES = [
  ['up', 'check', 'Up'],
  ['degraded', 'alert', 'Degraded'],
  ['maintenance', 'alert', 'Maintenance'],
  ['safe_mode', 'x', 'Safe mode'],
  ['down', 'x', 'Unreachable'],
  ['auth_failed', 'x', 'Access refused'],
  ['tls_mismatch', 'x', 'Certificate changed'],
  ['identity_changed', 'x', 'Identity changed'],
  ['unsupported', 'minus', 'Unsupported'],
  ['pending', 'minus', 'First poll pending'],
]

describe('StateBadge', () => {
  it('renders each of the ten states', () => {
    expect(CASES).toHaveLength(10)
    for (const [state, glyph, label] of CASES) {
      const { container, unmount } = render(<StateBadge state={state} />)
      expect(container.querySelector(`svg[data-glyph="${glyph}"] path`)).toHaveAttribute('d')
      expect(container.textContent).toBe(label)
      unmount()
    }
    const unknown = render(<StateBadge state="<b>new</b>" />)
    expect(unknown.container.textContent).toBe('Not read')
    expect(unknown.container.querySelector('b')).toBeNull()
  })
})
