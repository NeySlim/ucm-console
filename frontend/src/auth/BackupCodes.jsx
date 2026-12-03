import { useTranslation } from 'react-i18next'
import Icon from '../components/Icon.jsx'
import { downloadCodes } from './flow.js'

/** Backup codes shown once: held by the page that received them, never written to the browser's storage. */
export default function BackupCodes({ codes }) {
  const { t } = useTranslation()
  return (
    <div className="codes">
      <ul className="codes-list mono" aria-label={t('auth:enroll.backupTitle')}>
        {codes.map((code) => (
          <li key={code}>{code}</li>
        ))}
      </ul>
      <button type="button" className="btn" onClick={() => downloadCodes(codes)}>
        <Icon name="download" />
        {t('auth:enroll.download')}
      </button>
    </div>
  )
}
