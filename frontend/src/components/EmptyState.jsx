/** Nothing to show: a title, a sentence that says why or what to do, actions. */
export default function EmptyState({ title, children, actions, role }) {
  return (
    <div className="empty" role={role}>
      {title ? <b>{title}</b> : null}
      {children ? <p>{children}</p> : null}
      {actions ? <div className="acts">{actions}</div> : null}
    </div>
  )
}
