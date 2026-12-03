import { useState } from 'react'
import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import Icon from '../../components/Icon.jsx'
import { canReach } from '../../shell/access.js'
import { useSession } from '../../shell/session.jsx'
import EditInstance from './EditInstance.jsx'
import RemoveInstance from './RemoveInstance.jsx'
import ReplaceKey from './ReplaceKey.jsx'
import ReviewCertificate from './ReviewCertificate.jsx'
import ReviewIdentity from './ReviewIdentity.jsx'

/** The entry of the add wizard, for the roles that may add an instance only. */
export function AddEntry() {
  const { t } = useTranslation()
  const { operator } = useSession()
  if (!canReach(operator?.role, 'enroll')) return null
  return (
    <Link className="btn pri" to="/instances/add">
      <Icon name="plus" />
      {t('enroll:add.title')}
    </Link>
  )
}

/**
 * The changes an administrator makes to one instance, each in its own box: edit, replace the key, review the
 * certificate or the identity, remove. The boxes read the instance in full when they open.
 */
export function InstanceActions({ instance, onChanged }) {
  const { t } = useTranslation()
  const { operator } = useSession()
  const [box, setBox] = useState(null)
  const [detail, setDetail] = useState(null)
  const [reported, setReported] = useState(null)
  if (!canReach(operator?.role, 'enroll')) return null

  const open = async (which) => {
    try {
      setDetail(await api.get(`/instances/${instance.id}`, { scope: false }))
      setBox(which)
    } catch {
      onChanged?.()
    }
  }
  const close = () => setBox(null)
  const changed = () => onChanged?.()

  return (
    <span className="inst-acts">
      <button type="button" className="btn sm" onClick={() => open('edit')}>{t('enroll:edit.title', { name: instance.name })}</button>
      <button type="button" className="btn sm" onClick={() => open('key')}>{t('enroll:key.open')}</button>
      <button type="button" className="btn sm" onClick={() => open('tls')}>{t('enroll:diag.tlsReview')}</button>
      <button type="button" className="btn sm" onClick={() => open('remove')}>{t('enroll:remove.submit')}</button>
      {detail ? (
        <>
          <EditInstance open={box === 'edit'} instance={detail} onClose={close} onSaved={(data) => { changed(); if (data?.key_erased || (data && !data.has_key)) { setDetail(data); setBox('key') } }} />
          <ReplaceKey
            open={box === 'key'}
            instance={detail}
            onClose={close}
            onSaved={changed}
            onReviewCertificate={() => setBox('tls')}
            onReviewIdentity={(id) => { setReported(id); setBox('identity') }}
          />
          <ReviewCertificate open={box === 'tls'} instance={detail} onClose={close} onTrusted={changed} />
          <ReviewIdentity open={box === 'identity'} instance={detail} reported={reported} onClose={close} onAccepted={changed} onRemove={() => setBox('remove')} />
          <RemoveInstance open={box === 'remove'} instance={detail} onClose={close} onRemoved={changed} />
        </>
      ) : null}
    </span>
  )
}
