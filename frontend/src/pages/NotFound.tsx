import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router'
import { Lens } from '../components/Brand'

export default function NotFound() {
  return (
    <div className="mx-auto flex max-w-xl flex-col items-center px-5 py-24 text-center">
      <Lens className="mb-6 size-24 opacity-80" />
      <p className="eyebrow mb-2">Error 404</p>
      <h1 className="text-2xl font-semibold tracking-tight text-ink">Este expediente no existe</h1>
      <p className="mt-2 text-sm text-muted">
        La ruta que buscas no forma parte de LupaCop. Vuelve al inicio para hacer una nueva consulta sobre SECOP II.
      </p>
      <Link
        to="/"
        viewTransition
        className="mt-6 inline-flex items-center gap-2 rounded-xl bg-ink px-4 py-2.5 text-sm font-medium text-canvas transition-colors hover:bg-accent hover:text-accent-ink"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        Volver al inicio
      </Link>
    </div>
  )
}
