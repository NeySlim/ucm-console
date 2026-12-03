import { Link } from 'react-router'
import { VerdictMark } from './Verdict.jsx'

/** A figure: its name, value and a line under it with an optional verdict; a link when `to` is given. */
export default function Tile({ label, value, sub, verdict, to }) {
  const body = (
    <>
      <div className="k">{label}</div>
      <div className="v">{value}</div>
      {sub || verdict ? (
        <div className="s">
          {verdict ? <VerdictMark value={verdict} /> : null}
          {sub ? <span>{sub}</span> : null}
        </div>
      ) : null}
    </>
  )
  return to ? <Link className="tile" to={to}>{body}</Link> : <div className="tile">{body}</div>
}
