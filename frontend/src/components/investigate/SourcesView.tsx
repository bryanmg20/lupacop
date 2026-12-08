import { Building2, Calendar, Check, Copy, ExternalLink, FileText, MapPin, UserCheck } from 'lucide-react'
import { useState } from 'react'
import { formatCOP, formatCOPCompact, formatDate } from '../../lib/format'
import type { SourceReference } from '../../lib/types'
import { Drawer } from '../Drawer'

function CopyIdButton({ id }: { id: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(id)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch {
      /* ignore */
    }
  }
  return (
    <button
      type="button"
      onClick={copy}
      className="inline-flex items-center gap-1 rounded-md border border-line bg-surface-2 px-2 py-0.5 font-mono text-[11px] text-muted transition-colors hover:text-ink"
      title="Copiar ID de registro"
    >
      {copied ? <Check className="size-3 text-ok" aria-hidden="true" /> : <Copy className="size-3" aria-hidden="true" />}
      {id}
    </button>
  )
}

export function SourcesView({ sources }: { sources: SourceReference[] }) {
  const [selected, setSelected] = useState<SourceReference | null>(null)

  if (sources.length === 0) return null

  return (
    <>
      <ul className="grid gap-3.5 md:grid-cols-2">
        {sources.map((src, idx) => (
          <li key={`${src.record_id}-${idx}`}>
            <article className="card group flex h-full flex-col justify-between gap-4 p-4 transition-colors hover:border-line-strong">
              <div className="space-y-2.5">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="eyebrow">Contrato #{idx + 1}</p>
                    <h3 className="mt-0.5 line-clamp-2 text-sm font-semibold text-ink">
                      {src.entity_name || 'Entidad sin especificar'}
                    </h3>
                  </div>
                  {src.contract_value != null && (
                    <span
                      className="num shrink-0 rounded-lg bg-accent-soft px-2 py-1 text-xs font-semibold text-accent-strong"
                      title={formatCOP(src.contract_value)}
                    >
                      {formatCOPCompact(src.contract_value)}
                    </span>
                  )}
                </div>

                {src.contract_object && (
                  <p className="line-clamp-3 text-xs leading-relaxed text-muted">{src.contract_object}</p>
                )}

                <dl className="flex flex-wrap gap-x-4 gap-y-1.5 pt-1 text-[11px] text-subtle">
                  {src.provider_name && (
                    <div className="inline-flex max-w-full items-center gap-1 truncate">
                      <UserCheck className="size-3 shrink-0" aria-hidden="true" />
                      <dt className="sr-only">Proveedor</dt>
                      <dd className="truncate">{src.provider_name}</dd>
                    </div>
                  )}
                  {src.department && (
                    <div className="inline-flex items-center gap-1">
                      <MapPin className="size-3 shrink-0" aria-hidden="true" />
                      <dt className="sr-only">Departamento</dt>
                      <dd>{src.department}</dd>
                    </div>
                  )}
                  {src.signing_date && (
                    <div className="num inline-flex items-center gap-1">
                      <Calendar className="size-3 shrink-0" aria-hidden="true" />
                      <dt className="sr-only">Fecha de firma</dt>
                      <dd>{formatDate(src.signing_date)}</dd>
                    </div>
                  )}
                </dl>
              </div>

              <div className="flex items-center justify-between gap-2 border-t border-line/80 pt-3">
                <button
                  type="button"
                  onClick={() => setSelected(src)}
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-2 transition-colors hover:text-accent"
                >
                  <FileText className="size-3.5" aria-hidden="true" />
                  Ver ficha completa
                </button>
                {src.process_url ? (
                  <a
                    href={src.process_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface-2 px-2.5 py-1 text-xs font-medium text-ink transition-colors hover:border-accent/60 hover:text-accent"
                  >
                    Ver en SECOP II <ExternalLink className="size-3" aria-hidden="true" />
                  </a>
                ) : (
                  <span className="text-[11px] text-subtle">Sin enlace externo</span>
                )}
              </div>
            </article>
          </li>
        ))}
      </ul>

      <Drawer
        open={selected !== null}
        onClose={() => setSelected(null)}
        eyebrow="Ficha de contrato SECOP II"
        title={selected?.entity_name || 'Detalle del contrato'}
        footer={
          selected && (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <CopyIdButton id={selected.record_id} />
              {selected.process_url && (
                <a
                  href={selected.process_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-2 rounded-xl bg-ink px-4 py-2 text-xs font-medium text-canvas transition-colors hover:bg-accent hover:text-accent-ink"
                >
                  Abrir en SECOP II <ExternalLink className="size-3.5" aria-hidden="true" />
                </a>
              )}
            </div>
          )
        }
      >
        {selected && (
          <div className="space-y-6">
            {selected.contract_value != null && (
              <div className="rounded-xl border border-accent/30 bg-accent-soft p-4">
                <p className="eyebrow text-accent-strong">Valor del contrato</p>
                <p className="num mt-1 text-2xl font-semibold text-ink">{formatCOP(selected.contract_value)}</p>
                <p className="num mt-0.5 text-xs text-muted">{formatCOPCompact(selected.contract_value)}</p>
              </div>
            )}

            <dl className="grid gap-4 text-sm">
              <div className="space-y-1">
                <dt className="eyebrow flex items-center gap-1.5">
                  <Building2 className="size-3" aria-hidden="true" /> Entidad estatal
                </dt>
                <dd className="font-medium text-ink">{selected.entity_name || '—'}</dd>
              </div>
              <div className="space-y-1">
                <dt className="eyebrow flex items-center gap-1.5">
                  <UserCheck className="size-3" aria-hidden="true" /> Proveedor adjudicado
                </dt>
                <dd className="text-ink-2">{selected.provider_name || '—'}</dd>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-1">
                  <dt className="eyebrow flex items-center gap-1.5">
                    <MapPin className="size-3" aria-hidden="true" /> Departamento
                  </dt>
                  <dd className="text-ink-2">{selected.department || '—'}</dd>
                </div>
                <div className="space-y-1">
                  <dt className="eyebrow flex items-center gap-1.5">
                    <Calendar className="size-3" aria-hidden="true" /> Fecha de firma
                  </dt>
                  <dd className="num text-ink-2">
                    {selected.signing_date ? formatDate(selected.signing_date) : '—'}
                  </dd>
                </div>
              </div>
              <div className="space-y-1.5 border-t border-line pt-4">
                <dt className="eyebrow">Objeto del contrato</dt>
                <dd className="leading-relaxed text-ink-2">
                  {selected.contract_object || 'No registrado en este resumen.'}
                </dd>
              </div>
            </dl>
          </div>
        )}
      </Drawer>
    </>
  )
}
