import { cloneElement, isValidElement, useId } from 'react'

/** A labelled control (UCM's field geometry): the child control gets its id, hint and error wiring. */
export default function Field({ label, hint, error, required = false, children }) {
  const id = useId()
  const hintId = hint ? `${id}-hint` : undefined
  const errorId = error ? `${id}-error` : undefined
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined
  const control = isValidElement(children)
    ? cloneElement(children, {
        id: children.props.id ?? id,
        className: children.props.className ?? 'ui-control',
        'aria-describedby': describedBy,
        'aria-invalid': error ? true : children.props['aria-invalid'],
        required: required || undefined,
      })
    : children
  return (
    <div className="ui-field">
      <label className="ui-label" htmlFor={isValidElement(children) ? (children.props.id ?? id) : undefined}>
        {label}
        {required ? <span className="ui-required" aria-hidden="true">*</span> : null}
      </label>
      {control}
      {hint ? <p className="ui-help" id={hintId}>{hint}</p> : null}
      {error ? <p className="ui-error" id={errorId} role="alert">{error}</p> : null}
    </div>
  )
}
