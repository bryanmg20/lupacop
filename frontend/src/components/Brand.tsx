import { useId } from 'react'

export function LensMark({ className = 'size-5' }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className}>
      <circle cx="10.5" cy="10.5" r="6.5" stroke="currentColor" strokeWidth="2.2" />
      <path d="M15.4 15.4 20.5 20.5" stroke="var(--color-accent)" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  )
}

export function Wordmark() {
  return (
    <span className="flex items-center gap-2">
      <LensMark />
      <span className="font-serif text-[1.2rem] font-semibold tracking-tight">
        Lupa<span className="text-accent">Cop</span>
      </span>
    </span>
  )
}

/** Big decorative lens used in the hero and loading states. */
export function Lens({ className = '', scanning = false }: { className?: string; scanning?: boolean }) {
  const gid = useId()
  return (
    <svg viewBox="0 0 200 200" fill="none" aria-hidden="true" className={className}>
      <defs>
        <radialGradient id={`${gid}-glass`} cx="40%" cy="35%" r="70%">
          <stop offset="0%" stopColor="var(--color-accent)" stopOpacity="0.16" />
          <stop offset="70%" stopColor="var(--color-accent)" stopOpacity="0.04" />
          <stop offset="100%" stopColor="var(--color-accent)" stopOpacity="0" />
        </radialGradient>
      </defs>
      <g className={scanning ? 'origin-center animate-lens-scan' : undefined}>
        <circle cx="86" cy="86" r="58" fill={`url(#${gid}-glass)`} />
        <circle cx="86" cy="86" r="58" stroke="var(--color-accent)" strokeWidth="6" />
        <circle cx="86" cy="86" r="46" stroke="var(--color-accent)" strokeOpacity="0.25" strokeWidth="1.5" strokeDasharray="3 6" />
        <path d="M58 70a34 34 0 0 1 22-18" stroke="var(--color-accent)" strokeOpacity="0.5" strokeWidth="4" strokeLinecap="round" />
        <path d="M128 128l42 42" stroke="var(--color-accent)" strokeWidth="14" strokeLinecap="round" />
      </g>
    </svg>
  )
}
