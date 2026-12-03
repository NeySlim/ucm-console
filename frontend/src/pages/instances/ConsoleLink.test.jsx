import { render, screen, within } from '@testing-library/react'
import ConsoleLink from './ConsoleLink.jsx'
import { ToastProvider } from '../../components/Toast.jsx'
import { KEY, NOW, PIN, instance } from './testing.js'

function show(extra) {
  render(
    <ToastProvider>
      <ConsoleLink instance={instance(5, 'Client A', [], extra)} now={NOW} />
    </ToastProvider>,
  )
  return screen.getByRole('heading', { name: 'Console link' }).closest('section')
}

const pairs = (hex) => hex.toUpperCase().match(/.{2}/g).join(':')

describe('ConsoleLink', () => {
  it('shows the key prefix, never a key', () => {
    // even an answer that carried more than the prefix shows only the prefix field
    const card = show({ api_key: KEY })
    expect(within(card).getByText('ucm_ak_01234…')).toBeInTheDocument()
    expect(card.textContent).not.toContain(KEY)
    expect(card.textContent).not.toContain('0123456789abcdef')
    // the pinned public key in full, and copyable
    expect(card.querySelector('[data-pin]')).toHaveTextContent(pairs(PIN))
    expect(within(card).getByRole('button', { name: 'Copy Pinned key (SHA-256)' })).toBeInTheDocument()
    expect(within(card).getByText('read:instance, write:backups')).toBeInTheDocument()
    expect(within(card).getByText('192.0.2.10/32')).toBeInTheDocument()
    expect(within(card).getByText('in 200 d')).toBeInTheDocument()
    expect(within(card).getByText('This key only, encrypted. No CA key, no archive, no password.')).toBeInTheDocument()
    expect(card.querySelectorAll('[data-warning]')).toHaveLength(0)
  })

  it('warns on no expiry and no network', () => {
    const card = show({ key_expires_at: null, key_networks: null })
    const warnings = [...card.querySelectorAll('[data-warning]')]
    expect(warnings.map((w) => w.textContent)).toEqual([
      'Never. Set an expiry on the instance.',
      'Any address. Restrict the key to the console’s address on the instance.',
    ])
    for (const w of warnings) expect(w.querySelector('[data-verdict]').dataset.verdict).toBe('warn')
    // a key expiring within 14 days is said in the watch colour
    document.body.innerHTML = ''
    const soon = show({ key_expires_at: new Date(NOW + 9 * 86400000).toISOString() })
    expect(within(soon).getByText('in 9 d')).toHaveClass('t-warn')
  })
})
