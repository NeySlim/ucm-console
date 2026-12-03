import { useId } from 'react'

// UCM's mark (favicon.svg), its gradients drawn with the logo tokens of tokens.css
export default function Logo() {
  const id = useId().replace(/:/g, '')
  return (
    <svg className="logo" viewBox="0 0 48 56" fill="none" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id={`${id}a`} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" className="l1a" />
          <stop offset="50%" className="l1b" />
          <stop offset="100%" className="l1c" />
        </linearGradient>
        <linearGradient id={`${id}b`} x1="100%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" className="l2a" />
          <stop offset="100%" className="l2b" />
        </linearGradient>
        <linearGradient id={`${id}c`} x1="50%" y1="0%" x2="50%" y2="100%">
          <stop offset="0%" className="l3a" />
          <stop offset="100%" className="l3b" />
        </linearGradient>
      </defs>
      <path d="M24 3 C16 3 6 9 5 13 C4 20 3 32 24 51 C45 32 44 20 43 13 C42 9 32 3 24 3Z" fill={`url(#${id}c)`} stroke={`url(#${id}a)`} strokeWidth="2.5" strokeLinejoin="round" />
      <path d="M17 18v11a7 7 0 0 0 14 0V18" fill="none" stroke={`url(#${id}a)`} strokeWidth="5" strokeLinecap="round" />
      <circle cx="24" cy="11" r="2.5" fill={`url(#${id}b)`} />
    </svg>
  )
}
