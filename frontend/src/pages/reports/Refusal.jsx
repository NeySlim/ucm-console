import { useTranslation } from 'react-i18next'
import { refusalKey } from './refusals.js'

/** The refusal said in the interface's words; any other failure says the console did not answer. */
export default function Refusal({ error, nature }) {
  const { t } = useTranslation()
  return (
    <p className="rp-refusal" role="alert">
      {t(refusalKey(error, nature) ?? 'common:loadError')}
    </p>
  )
}
