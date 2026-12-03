import { render, screen, within } from '@testing-library/react'
import Posture from './Posture.jsx'
import { NOW, finding, instance, postureOf, stateView } from './testing.js'

const INSTANCE = instance(5, 'Client A', ['env:production', 'client:a'])

function show(dims) {
  render(<Posture posture={postureOf(5, dims)} instance={INSTANCE} state={stateView()} now={NOW} />)
  return screen.getByRole('heading', { name: 'Posture' }).closest('section')
}

describe('Posture', () => {
  it('six dimensions each with glyph and sentence', () => {
    const card = show()
    const lines = card.querySelectorAll('li[data-dimension]')
    expect([...lines].map((l) => l.dataset.dimension)).toEqual(['availability', 'expiry', 'backup', 'version', 'compliance', 'link'])
    for (const line of lines) {
      expect(line.querySelector('[data-glyph]')).not.toBeNull()
      expect(line.querySelector('span:last-child').textContent.trim()).not.toBe('')
    }
    // revocation waits for its data (I10): not drawn
    expect(within(card).queryByText('Revocation')).toBeNull()
    const sentence = (d) => card.querySelector(`li[data-dimension="${d}"] > span:last-child`).textContent
    const glyph = (d) => card.querySelector(`li[data-dimension="${d}"] [data-verdict]`).dataset.verdict
    expect(sentence('availability')).toBe('Answers, all checks pass')
    expect(sentence('expiry')).toBe('Next CA expiry in 210 days')
    expect(sentence('backup')).toBe('Newest archive 26 h ago, objective 24 h')
    expect(glyph('backup')).toBe('warn')
    expect(sentence('version')).toBe('Up to date')
    // FIPS not requested is neutral, never "in order" (choice 6)
    expect(sentence('compliance')).toBe('FIPS mode not requested')
    expect(glyph('compliance')).toBe('na')
    expect(sentence('link')).toBe('Key valid 200 more days, certificate pinned')
    expect(within(card).getByText('The same seven dimensions as the fleet views, for this instance only.')).toBeInTheDocument()
  })

  it('not read is drawn as not read', () => {
    const card = show({ backup: finding('unread', 'not_read', { state: 'down' }), availability: finding('action', 'down', { since: new Date(NOW - 26 * 60000).toISOString() }) })
    const line = card.querySelector('li[data-dimension="backup"]')
    expect(line.querySelector('[data-verdict]').dataset.verdict).toBe('na')
    expect(line).toHaveTextContent('Not read')
    expect(card.querySelector('li[data-dimension="availability"]')).toHaveTextContent('No answer for 26 min')
  })

  it('legacy instance sentence only when the server says so', () => {
    const legacy = 'UCM older than 3.5: this key reaches more than its scopes. Update the instance.'
    const card = show({ link: finding('ok', 'link_ok') })
    expect(within(card).queryByText(legacy)).toBeNull()
    document.body.innerHTML = ''
    const flagged = show({ link: finding('watch', 'legacy_instance') })
    const line = flagged.querySelector('li[data-dimension="link"]')
    expect(line).toHaveTextContent(legacy)
    expect(line.querySelector('[data-verdict]').dataset.verdict).toBe('warn')
  })
})
