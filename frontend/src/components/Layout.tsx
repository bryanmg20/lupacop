import { History, MessageSquare } from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useSearchParams } from 'react-router'
import { Wordmark } from './Brand'
import { Drawer } from './Drawer'
import { FeedbackDrawer } from './FeedbackDrawer'
import { HealthBadge } from './HealthBadge'
import { HistoryList } from './History'
import { ThemeToggle } from './ThemeToggle'
import { useHistory } from '../hooks/useHistory'

const navClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-lg px-3 py-1.5 text-sm transition-colors ${
    isActive ? 'bg-surface-2 text-ink font-medium' : 'text-muted hover:text-ink hover:bg-surface-2/70'
  }`

export function Layout() {
  const [historyOpen, setHistoryOpen] = useState(false)
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const history = useHistory()
  const [params] = useSearchParams()
  const location = useLocation()

  return (
    <div className="flex min-h-dvh flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-lg focus:bg-ink focus:px-3 focus:py-2 focus:text-canvas"
      >
        Saltar al contenido
      </a>
      <header className="no-print sticky top-0 z-30 border-b border-line bg-canvas/95">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-4 px-5">
          <Link to="/" viewTransition className="shrink-0 rounded-lg" aria-label="LupaCop, inicio">
            <Wordmark />
          </Link>
          <nav aria-label="Principal" className="ml-2 hidden items-center gap-1 md:flex">
            <NavLink to="/" end viewTransition className={navClass}>
              Investigar
            </NavLink>
            <NavLink to="/como-funciona" viewTransition className={navClass}>
              Cómo funciona
            </NavLink>
          </nav>
          <div className="ml-auto flex items-center gap-1.5">
            <HealthBadge />
            <button
              type="button"
              onClick={() => setHistoryOpen(true)}
              className="relative grid size-9 place-items-center rounded-lg text-muted transition-colors hover:bg-surface-2 hover:text-ink"
              aria-label={`Consultas guardadas (${history.length})`}
            >
              <History className="size-[18px]" aria-hidden />
              {history.length > 0 && (
                <span className="num absolute -top-0.5 -right-0.5 grid min-w-4 place-items-center rounded-full bg-accent px-1 text-[9px] leading-4 font-semibold text-accent-ink">
                  {history.length}
                </span>
              )}
            </button>
            <ThemeToggle />
            <a
              href="https://github.com/bryanmg20/lupacop"
              target="_blank"
              rel="noreferrer"
              className="hidden size-9 place-items-center rounded-lg text-muted transition-colors hover:bg-surface-2 hover:text-ink sm:grid"
              aria-label="Código fuente en GitHub"
            >
              <svg viewBox="0 0 24 24" fill="currentColor" className="size-[18px]" aria-hidden="true">
                <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844a9.59 9.59 0 0 1 2.504.337c1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.02 10.02 0 0 0 22 12.017C22 6.484 17.522 2 12 2Z" />
              </svg>
            </a>
          </div>
        </div>
        <nav aria-label="Principal móvil" className="flex gap-1 border-t border-line/70 px-4 py-1.5 md:hidden">
          <NavLink to="/" end viewTransition className={navClass}>
            Investigar
          </NavLink>
          <NavLink to="/como-funciona" viewTransition className={navClass}>
            Cómo funciona
          </NavLink>
        </nav>
      </header>

      <main id="main" className="flex-1">
        <Outlet />
      </main>

      <footer className="no-print mt-24 border-t border-line">
        <div className="mx-auto flex max-w-7xl flex-col gap-4 px-5 py-8 text-xs text-subtle sm:flex-row sm:items-center sm:justify-between">
          <p className="max-w-xl leading-relaxed">
            Datos abiertos de <strong className="font-medium text-muted">SECOP II</strong> (Colombia Compra
            Eficiente). Las respuestas se redactan con IA: verifica siempre en la fuente oficial. LupaCop no es un
            sitio oficial del Estado colombiano. Las consultas se registran de forma anónima para mejorar LupaCop (sin
            datos personales ni IPs).
          </p>
          <div className="flex shrink-0 flex-wrap items-center gap-4">
            <button
              type="button"
              onClick={() => setFeedbackOpen(true)}
              className="inline-flex items-center gap-1.5 font-medium text-muted underline decoration-line-strong underline-offset-4 transition-colors hover:text-accent"
            >
              <MessageSquare className="size-3.5" aria-hidden="true" />
              Enviar comentarios
            </button>
            <p className="shrink-0">Proyecto independiente · código abierto</p>
          </div>
        </div>
      </footer>

      <FeedbackDrawer open={feedbackOpen} onClose={() => setFeedbackOpen(false)} />

      <Drawer
        open={historyOpen}
        onClose={() => setHistoryOpen(false)}
        eyebrow="Guardadas en este navegador"
        title="Tus consultas"
      >
        <HistoryList
          key={location.key}
          activeQuestion={params.get('q') ?? undefined}
          onNavigate={() => setHistoryOpen(false)}
        />
      </Drawer>
    </div>
  )
}
