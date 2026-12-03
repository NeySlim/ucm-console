import { act, fireEvent, screen } from '@testing-library/react'
import ScopeSwitcher from './ScopeSwitcher.jsx'
import { api } from '../api/client.js'
import { currentScope, setScope } from '../scope/store.js'
import { fakeFetch, renderWithSession, sessionOf } from '../test-utils.jsx'

const open = () => fireEvent.click(screen.getByRole('button', { name: /Scope/ }))
const optionNames = () => [...document.querySelectorAll('.scope-menu button')].map((b) => b.firstChild.textContent)

afterEach(() => vi.restoreAllMocks())

describe('ScopeSwitcher', () => {
  it('lists the labels of the operator scope', () => {
    // two labels or more: the whole scope comes first and is chosen, with the count of the scope
    const scoped = sessionOf('fleet_viewer', { wholeFleet: false, labels: [{ name: 'client:a', instances: 2 }, { name: 'env:lab', instances: 2 }] })
    let view = renderWithSession(<ScopeSwitcher total={3} />, { session: scoped })
    expect(screen.getByRole('button', { name: /Scope/ })).toHaveTextContent('My whole scope3')
    expect(currentScope()).toBe(null)
    open()
    expect(optionNames()).toEqual(['My whole scope', 'client:a', 'env:lab'])
    expect(screen.getByText('By label')).toBeInTheDocument()
    expect(screen.queryByText('Whole fleet')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /client:a/ }))
    expect(currentScope()).toBe('client:a')
    open()
    fireEvent.click(screen.getByRole('button', { name: /My whole scope/ }))
    expect(currentScope()).toBe(null)
    view.unmount()

    // one label: no head entry, the label is the scope
    const single = sessionOf('fleet_viewer', { wholeFleet: false, labels: [{ name: 'client:a', instances: 2 }] })
    view = renderWithSession(<ScopeSwitcher total={2} />, { session: single })
    expect(screen.getByRole('button', { name: /Scope/ })).toHaveTextContent('client:a')
    expect(currentScope()).toBe('client:a')
    open()
    expect(optionNames()).toEqual(['client:a'])
    expect(setScope(null)).toBe(false)
    view.unmount()

    renderWithSession(<ScopeSwitcher total={12} />, { session: sessionOf('console_admin') })
    expect(screen.getByRole('button', { name: /Scope/ })).toHaveTextContent('Whole fleet')
    open()
    expect(optionNames()).toEqual(['Whole fleet', 'env:production', 'client:a'])
  })

  it('adds the scope to API calls', async () => {
    const fetch = fakeFetch({ '/collector': [200, { data: {} }], '/auth/session': [200, { data: {} }] })
    vi.stubGlobal('fetch', fetch)
    renderWithSession(<ScopeSwitcher total={12} />)
    await api.get('/collector')
    expect(fetch.calls[0].url).toBe('/api/v1/collector')
    open()
    fireEvent.click(screen.getByRole('button', { name: /client:a/ }))
    expect(screen.getByRole('button', { name: /Scope/ })).toHaveTextContent('client:a')
    await api.get('/collector', { query: { horizon: 30 } })
    const url = new URL(fetch.calls[1].url, 'http://console.test')
    expect(url.pathname).toBe('/api/v1/collector')
    expect(url.searchParams.get('scope')).toBe('client:a')
    expect(url.searchParams.get('horizon')).toBe('30')
    await api.get('/auth/session', { scope: false })
    expect(fetch.calls[2].url).toBe('/api/v1/auth/session')
    vi.unstubAllGlobals()
  })

  it('keeps the choice across reloads', async () => {
    renderWithSession(<ScopeSwitcher total={12} />)
    open()
    fireEvent.click(screen.getByRole('button', { name: /env:production/ }))
    // a reload: fresh modules, the same browser storage
    vi.resetModules()
    const { configureScope, currentScope } = await import('../scope/store.js')
    expect(currentScope()).toBe(null)
    act(() => configureScope({ username: 'user-console_admin', wholeFleet: true, labels: ['env:production', 'client:a'] }))
    expect(currentScope()).toBe('env:production')
    // another operator of the same browser does not inherit it, nor a label outside the scope
    configureScope({ username: 'someone-else', wholeFleet: true, labels: ['env:production'] })
    expect(currentScope()).toBe(null)
    configureScope({ username: 'user-console_admin', wholeFleet: true, labels: ['client:a'] })
    expect(currentScope()).toBe(null)
  })

  it('survives a storage that throws', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('storage disabled')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('storage disabled')
    })
    const fetch = fakeFetch({ '/collector': [200, { data: {} }] })
    vi.stubGlobal('fetch', fetch)
    renderWithSession(<ScopeSwitcher total={12} />)
    expect(screen.getByRole('button', { name: /Scope/ })).toHaveTextContent('Whole fleet')
    open()
    fireEvent.click(screen.getByRole('button', { name: /client:a/ }))
    expect(screen.getByRole('button', { name: /Scope/ })).toHaveTextContent('client:a')
    await api.get('/collector')
    expect(new URL(fetch.calls[0].url, 'http://console.test').searchParams.get('scope')).toBe('client:a')
    vi.unstubAllGlobals()
  })
})
