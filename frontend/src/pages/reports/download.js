import { requestFile } from '../../api/client.js'

/**
 * The query and body of a report's request: the preview and the file name the same scope, period and language.
 * `scope` null is the operator's whole scope; no scope is then sent.
 */
export function reportParams({ scope, period, lang }) {
  return { period, lang, ...(scope ? { scope } : {}) }
}

/** Hands `blob` to the browser as a download named `name`: no address that names the report's parameters. */
export function saveFile(blob, name) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.rel = 'noopener'
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  link.remove()
  // the download has started from the click; the object is released once the browser has taken it
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Produces the report by a write (CSRF token, audited) and saves the file the server returns. */
export async function downloadReport(nature, format, choice) {
  const params = reportParams(choice)
  const { blob, name } = await requestFile('POST', `/reports/${encodeURIComponent(nature)}`, {
    body: { format, ...params },
    scope: false,
  })
  saveFile(blob, name || `${nature}-${choice.period}.${format}`)
}
