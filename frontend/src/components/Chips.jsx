import { Link } from 'react-router'

/** Labels or instances as chips: `{ key, label, value, to }`, `value` in the text colour. */
export default function Chips({ items }) {
  return (
    <span className="chips">
      {items.map((c) => {
        const inner = (
          <>
            {c.label != null ? <span>{c.label}</span> : null}
            {c.value != null ? <b>{c.value}</b> : null}
          </>
        )
        const key = c.key ?? `${c.label ?? ''}:${c.value ?? ''}`
        return c.to ? (
          <Link key={key} className="chip" to={c.to}>{inner}</Link>
        ) : (
          <span key={key} className="chip">{inner}</span>
        )
      })}
    </span>
  )
}
