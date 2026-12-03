/** A panel: heading, what sits at its right, content (padded unless `flush`), foot. */
export default function Card({ title, aside, foot, flush = false, children, ...rest }) {
  return (
    <section className="card" {...rest}>
      {title || aside ? (
        <header>
          {title ? <h2>{title}</h2> : null}
          {aside ? <span className="r">{aside}</span> : null}
        </header>
      ) : null}
      {flush ? children : <div className="body">{children}</div>}
      {foot ? <div className="foot">{foot}</div> : null}
    </section>
  )
}
