import { render } from '@testing-library/react'
import Verdict, { VerdictMark } from './Verdict.jsx'

const CASES = [
  ['ok', 'check', 'In order'],
  ['warn', 'alert', 'Needs attention'],
  ['bad', 'x', 'Action required'],
  ['na', 'minus', 'Not read'],
]

describe('Verdict', () => {
  it.each(CASES)('always renders a glyph and a sentence (%s)', (value, glyph, sentence) => {
    const pill = render(<Verdict value={value} />)
    expect(pill.container.querySelector(`svg[data-glyph="${glyph}"] path`)).toHaveAttribute('d')
    expect(pill.container.textContent).toBe(sentence)
    pill.unmount()

    const own = render(<Verdict value={value}>Newest archive 5 h ago</Verdict>)
    expect(own.container.querySelector(`svg[data-glyph="${glyph}"]`)).not.toBeNull()
    expect(own.container.textContent).toBe('Newest archive 5 h ago')
    own.unmount()

    const mark = render(<VerdictMark value={value} />)
    const square = mark.getByRole('img', { name: sentence })
    expect(square.querySelector(`svg[data-glyph="${glyph}"] path`)).toHaveAttribute('d')
    expect(square).toHaveAttribute('title', sentence)
  })
})
