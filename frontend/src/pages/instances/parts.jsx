import { useTranslation } from 'react-i18next'
import Icon from '../../components/Icon.jsx'
import { useToast } from '../../components/Toast.jsx'

/** A small button that copies `value` (an identifier, a fingerprint) and says so. */
export function CopyButton({ value, what }) {
  const { t } = useTranslation()
  const toast = useToast()
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      toast({ text: t('instances:copied', { what }) })
    } catch {
      toast({ text: t('instances:copyFailed'), tone: 'bad' })
    }
  }
  return (
    <button type="button" className="iconbtn copy" aria-label={t('instances:copy', { what })} title={t('instances:copy', { what })} onClick={copy}>
      <Icon name="file" />
    </button>
  )
}
