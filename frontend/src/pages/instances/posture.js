import { phrase } from '../overview/posture.js'
import { dataOf, verdictOf } from './data.js'

// The six dimensions of the MVP, in the mockup's order; revocation waits for its data (choice 6)
export const DIMENSIONS = ['availability', 'expiry', 'backup', 'version', 'compliance', 'link']
export const DIMENSION_NAME = {
  availability: 'posture:dimension.availability',
  expiry: 'posture:dimension.expiry',
  backup: 'posture:dimension.backup',
  version: 'posture:dimension.version',
  compliance: 'posture:dimension.compliance',
  link: 'posture:dimension.link',
}

/**
 * The sentence of one dimension's finding (`code`, `params` of B8): the overview's phrase, with what the finding
 * does not carry taken from the instance and its state view (key end, trust mode, newest archive).
 */
export function sentence(t, finding, { instance, state, now = Date.now() } = {}) {
  return phrase(t, finding, now, { instance, archiveAt: dataOf(state)?.backup?.last_archive_at })
}

/** How a finding is drawn: the server's verdict, except FIPS not requested, neutral (choice 6). */
export const toneOf = (finding) => (finding?.code === 'fips_not_requested' ? 'na' : verdictOf(finding?.verdict))
