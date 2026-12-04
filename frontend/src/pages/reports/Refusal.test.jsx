import { render, screen } from '@testing-library/react'
import i18n from '../../i18n/index.js'
import Refusal from './Refusal.jsx'

const outOfScope = { code: 'unknown_scope', status: 404 }

describe('Refusal', () => {
  it('a label outside the scope, in English and in French', async () => {
    const { unmount } = render(<Refusal error={outOfScope} nature="fleet_posture" />)
    expect(screen.getByRole('alert')).toHaveTextContent('No such label in your scope: the console refused the report.')
    unmount()
    await i18n.changeLanguage('fr')
    render(<Refusal error={outOfScope} nature="fleet_posture" />)
    expect(screen.getByRole('alert')).toHaveTextContent('Aucune étiquette de ce nom dans votre périmètre : la console a refusé le rapport.')
  })
})
