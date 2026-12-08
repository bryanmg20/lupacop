import { useEffect, useRef } from 'react'

/**
 * Decorative "magnifier" field: a wall of public-procurement vocabulary where a
 * lens follows the pointer (or drifts on its own) and reveals a highlighted layer.
 * Purely presentational: aria-hidden, no fabricated figures.
 */
const TERMS = [
  'Alimentación escolar PAE',
  'Mantenimiento vial',
  'Contratación directa',
  'Licitación pública',
  'Dotación hospitalaria',
  'Gobernación de Antioquia',
  'Selección abreviada',
  'Interventoría',
  'Valle del Cauca',
  'Prestación de servicios',
  'Mínima cuantía',
  'Obra pública',
  'Cundinamarca',
  'Concurso de méritos',
  'Suministro de insumos',
  'Bogotá D.C.',
  'Proveedor PYME',
  'Alcaldía municipal',
  'Pavimentación',
  'Atlántico',
  'Régimen especial',
  'Consultoría',
  'Santander',
  'Infraestructura educativa',
  'Agua potable',
  'Nariño',
  'Transporte escolar',
  'Bolívar',
  'Tecnología e innovación',
  'Seguridad alimentaria',
]

function TermWall({ highlighted = false }: { highlighted?: boolean }) {
  return (
    <div className="flex flex-wrap content-start justify-center gap-x-6 gap-y-4 px-4 py-6 font-mono text-[13px] tracking-tight select-none">
      {Array.from({ length: 4 }).flatMap((_, row) =>
        TERMS.map((t, i) => (
          <span
            key={`${row}-${i}`}
            className={
              highlighted
                ? (i + row) % 5 === 0
                  ? 'rounded bg-highlight px-1 text-ink'
                  : 'text-ink'
                : 'text-ink/[0.13]'
            }
          >
            {t}
          </span>
        )),
      )}
    </div>
  )
}

export function MagnifierField() {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = ref.current
    if (!el) return
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let raf = 0
    let pointerActive = false
    let idleTimer = 0
    let pointerX = 0
    let pointerY = 0
    const initialRect = el.getBoundingClientRect()
    let curX = initialRect.width * 0.72
    let curY = initialRect.height * 0.4

    const set = (x: number, y: number) => {
      el.style.setProperty('--lx', `${x}px`)
      el.style.setProperty('--ly', `${y}px`)
    }

    const tick = (t: number) => {
      const r = el.getBoundingClientRect()
      const driftX = r.width * (0.5 + 0.32 * Math.sin(t / 2600))
      const driftY = r.height * (0.45 + 0.22 * Math.sin(t / 1900 + 1.3))
      const targetX = pointerActive ? pointerX : driftX
      const targetY = pointerActive ? pointerY : driftY

      const ease = pointerActive ? 0.18 : 0.06
      curX += (targetX - curX) * ease
      curY += (targetY - curY) * ease
      set(curX, curY)
      raf = requestAnimationFrame(tick)
    }

    const releasePointer = () => {
      pointerActive = false
      window.clearTimeout(idleTimer)
    }

    const onMove = (e: PointerEvent) => {
      const r = el.getBoundingClientRect()
      const outsideHero = e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
      const overInteractive = Boolean((e.target as HTMLElement | null)?.closest('form[role="search"], button, a, input, textarea'))
      if (outsideHero || overInteractive) {
        releasePointer()
        return
      }
      pointerActive = true
      pointerX = e.clientX - r.left
      pointerY = e.clientY - r.top
      window.clearTimeout(idleTimer)
      idleTimer = window.setTimeout(() => {
        pointerActive = false
      }, 1200)
    }

    if (reduced) {
      set(curX, curY)
    } else {
      raf = requestAnimationFrame(tick)
      window.addEventListener('pointermove', onMove, { passive: true })
      document.addEventListener('pointerleave', releasePointer)
      window.addEventListener('blur', releasePointer)
    }
    return () => {
      cancelAnimationFrame(raf)
      window.clearTimeout(idleTimer)
      window.removeEventListener('pointermove', onMove)
      document.removeEventListener('pointerleave', releasePointer)
      window.removeEventListener('blur', releasePointer)
    }
  }, [])

  const mask = 'radial-gradient(circle 120px at var(--lx, 70%) var(--ly, 40%), #000 98%, transparent 100%)'

  return (
    <div
      ref={ref}
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 overflow-hidden [mask-image:linear-gradient(to_bottom,#000_55%,transparent)]"
    >
      <TermWall />
      <div className="absolute inset-0" style={{ maskImage: mask, WebkitMaskImage: mask }}>
        <div className="absolute inset-0 bg-canvas" />
        <div className="relative scale-[1.06] origin-[var(--lx)_var(--ly)]">
          <TermWall highlighted />
        </div>
      </div>
      <div
        className="absolute size-[240px] -translate-x-1/2 -translate-y-1/2 rounded-full border-[5px] border-accent shadow-[0_0_0_1px_var(--color-line),0_20px_60px_-10px_color-mix(in_oklab,var(--color-accent)_45%,transparent)]"
        style={{ left: 'var(--lx, 70%)', top: 'var(--ly, 40%)' }}
      >
        <span className="absolute -right-[46px] -bottom-[46px] block h-[18px] w-[80px] origin-left rotate-45 rounded-full bg-accent" />
      </div>
    </div>
  )
}
