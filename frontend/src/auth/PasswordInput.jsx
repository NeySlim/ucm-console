import { forwardRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

const EYE = 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6z'

/** A password control with its "show" switch; the value is the caller's, never filled by the interface. */
const PasswordInput = forwardRef(function PasswordInput({ id, className, autoComplete, ...rest }, ref) {
  const { t } = useTranslation()
  const [shown, setShown] = useState(false)
  return (
    <div className="ui-control-wrap">
      <input {...rest} id={id} ref={ref} className={`${className || 'ui-control'} has-reveal`} type={shown ? 'text' : 'password'} autoComplete={autoComplete} spellCheck={false} autoCapitalize="off" />
      <button type="button" className="iconbtn reveal" aria-label={t('auth:login.showPassword')} aria-pressed={shown} aria-controls={id} onClick={() => setShown((s) => !s)}>
        <svg className="i" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
          <path d={EYE} />
        </svg>
      </button>
    </div>
  )
})

export default PasswordInput
