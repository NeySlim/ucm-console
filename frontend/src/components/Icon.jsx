import { PATHS } from './icons.js'

export default function Icon({ name, className = 'i', ...rest }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden="true" focusable="false" data-icon={name} {...rest}>
      <path d={PATHS[name]} />
    </svg>
  )
}
