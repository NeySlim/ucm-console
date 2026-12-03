import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import Login from './Login.jsx'
import { fakeFetch } from '../../test-utils.jsx'

const REFUSED = [401, { error: { code: 'refused', message: 'Incorrect username or password.' } }]

function fill(username, password) {
  fireEvent.change(screen.getByLabelText('Username'), { target: { value: username } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
}

afterEach(() => vi.unstubAllGlobals())

describe('Login', () => {
  const STATES = [
    { state: 'wrong password', user: 'dana', answer: REFUSED, text: 'Incorrect username or password.' },
    { state: 'unknown account', user: 'nobody', answer: REFUSED, text: 'Incorrect username or password.' },
    { state: 'disabled account', answer: [403, { error: { code: 'disabled', message: 'This account is disabled.' } }], text: 'This account is disabled. Ask a console administrator.' },
    { state: 'locked', answer: [429, { error: { code: 'locked', message: 'Later.', retry_after: 240 } }], text: 'Too many failed attempts. Try again in 4 min.', locked: true },
    { state: 'rate limited', answer: [429, { error: { code: 'rate_limited', message: 'Later.', retry_after: 20 } }], text: 'Too many failed attempts. Try again in 1 min.', locked: true },
    { state: 'console unreachable', answer: 'offline', text: 'The console did not answer. Check your connection and try again.' },
    { state: 'address not allowed', notice: 'notAllowed', text: 'Your address is not in the console’s access list.', noForm: true },
    { state: 'session expired', notice: 'expired', text: 'Your session expired after inactivity. Sign in again.' },
    { state: 'signed out', notice: 'signedOut', text: 'You are signed out.' },
  ]

  it.each(STATES)('shows each refusal state with its message: $state', async ({ user = 'dana', answer, notice, text, locked, noForm }) => {
    if (answer === 'offline') vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    else vi.stubGlobal('fetch', fakeFetch({ '/auth/login': answer }))
    const onAnswer = vi.fn()
    render(<Login notice={notice} onAnswer={onAnswer} />)
    if (noForm) {
      expect(screen.getByRole('alert')).toHaveTextContent(text)
      expect(screen.queryByLabelText('Username')).toBeNull()
      return
    }
    if (answer) fill(user, 'not the password')
    expect(await screen.findByText(text)).toBeInTheDocument()
    expect(onAnswer).not.toHaveBeenCalled()
    if (locked) await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeDisabled())
    // the refusal is the interface's own sentence, never the server's text
    expect(screen.queryByText('This account is disabled.')).toBeNull()
  })

  it('asks for both fields', async () => {
    const fetch = fakeFetch({})
    vi.stubGlobal('fetch', fetch)
    render(<Login onAnswer={vi.fn()} />)
    const username = screen.getByLabelText('Username')
    const password = screen.getByLabelText('Password')
    expect(username).toHaveValue('')
    expect(password).toHaveValue('')
    expect(username).toHaveAttribute('autocomplete', 'username')
    expect(password).toHaveAttribute('autocomplete', 'current-password')
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(screen.getByText('Enter your username.')).toBeInTheDocument()
    expect(screen.getByText('Enter your password.')).toBeInTheDocument()
    expect(username).toHaveFocus()
    fireEvent.change(username, { target: { value: 'dana' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(screen.queryByText('Enter your username.')).toBeNull()
    expect(password).toHaveFocus()
    expect(fetch.calls).toHaveLength(0)
  })

  it('does not render SSO', () => {
    render(<Login onAnswer={vi.fn()} />)
    expect(screen.queryByRole('button', { name: /SSO/ })).toBeNull()
    expect(screen.queryByText('or')).toBeNull()
    expect(screen.getAllByRole('button').map((b) => b.textContent)).not.toContain('Sign in with SSO')
  })

  it('hands the answer on and shows the password only when asked', async () => {
    vi.stubGlobal('fetch', fakeFetch({ '/auth/login': [200, { data: { state: 'second_factor', username: 'dana', csrf_token: 'c' } }] }))
    const onAnswer = vi.fn()
    render(<Login onAnswer={onAnswer} />)
    const password = screen.getByLabelText('Password')
    expect(password).toHaveAttribute('type', 'password')
    fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
    expect(password).toHaveAttribute('type', 'text')
    fill('dana', 'correct horse battery staple')
    await waitFor(() => expect(onAnswer).toHaveBeenCalledWith(expect.objectContaining({ state: 'second_factor' })))
  })
})
