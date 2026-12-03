import { fireEvent, screen } from '@testing-library/react'
import AccountMenu from './AccountMenu.jsx'
import { renderWithSession, sessionOf } from '../test-utils.jsx'
import { setFamily, setMode } from './theme.js'

const session = sessionOf('fleet_operator')
const openMenu = (name = 'Account: Dana Martin, Fleet operator') => fireEvent.click(screen.getByRole('button', { name }))

afterEach(() => {
  setFamily('atelier')
  setMode('system')
  window.localStorage.clear()
})

describe('AccountMenu', () => {
  it('switches theme family and mode', () => {
    renderWithSession(<AccountMenu operator={session.operator} />, { session })
    openMenu()
    expect(screen.getByRole('button', { name: 'Atelier' })).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Aurore' }))
    expect(document.documentElement.dataset.theme).toBe('aurore')
    expect(screen.getByRole('button', { name: 'Aurore' })).toHaveAttribute('aria-pressed', 'true')
    expect(window.localStorage.getItem('ucm-console-theme-family')).toBe('aurore')

    fireEvent.click(screen.getByRole('button', { name: 'Light' }))
    expect(document.documentElement.dataset.mode).toBe('light')
    expect(window.localStorage.getItem('ucm-console-theme-mode')).toBe('light')
    fireEvent.click(screen.getByRole('button', { name: 'Dark' }))
    expect(document.documentElement.dataset.mode).toBe('dark')
    expect(screen.getByTitle('Theme: Aurore, Dark')).toHaveAttribute('role', 'group')
    expect(screen.getByRole('link', { name: 'My account' })).toHaveAttribute('href', '/account')
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })

  it('switches language', async () => {
    renderWithSession(<AccountMenu operator={session.operator} />, { session })
    openMenu()
    fireEvent.click(screen.getByRole('button', { name: 'Français' }))
    expect(await screen.findByRole('button', { name: 'Se déconnecter' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Compte : Dana Martin, Opérateur du parc' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Français' })).toHaveAttribute('aria-pressed', 'true')
    expect(document.documentElement.lang).toBe('fr')
    expect(window.localStorage.getItem('ucm-console-language')).toBe('fr')
  })
})
