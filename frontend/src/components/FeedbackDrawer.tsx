import { CheckCircle2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { FEEDBACK_COMMENT_MAX, sendFeedback } from '../lib/api'
import { Drawer } from './Drawer'

interface FeedbackDrawerProps {
  open: boolean
  onClose: () => void
}

export function FeedbackDrawer({ open, onClose }: FeedbackDrawerProps) {
  const [comment, setComment] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const trimmedLen = comment.trim().length
  const canSubmit = trimmedLen >= 3 && trimmedLen <= FEEDBACK_COMMENT_MAX && !submitting

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!canSubmit) return
    setSubmitting(true)
    setError(null)
    try {
      await sendFeedback({ vote: 'general', comment: comment.trim() })
      setSubmitted(true)
      setComment('')
    } catch {
      setError('No pudimos enviar tus comentarios en este momento. Intenta de nuevo.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleReset = () => {
    setSubmitted(false)
    setError(null)
  }

  return (
    <Drawer
      open={open}
      onClose={onClose}
      eyebrow="Ayúdanos a mejorar"
      title="Enviar comentarios"
    >
      {submitted ? (
        <div className="space-y-4 py-4">
          <div className="flex items-start gap-3 rounded-lg border border-ok/30 bg-ok-soft p-4">
            <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-ok" aria-hidden="true" />
            <div className="space-y-1 text-sm">
              <p className="font-medium text-ink">Gracias por tu comentario</p>
              <p className="text-muted">
                Tu mensaje quedó registrado de forma anónima y nos ayudará a mejorar las respuestas y datos de LupaCop.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md bg-ink px-4 py-2 text-xs font-medium text-canvas transition-colors hover:bg-accent hover:text-accent-ink"
            >
              Cerrar
            </button>
            <button
              type="button"
              onClick={handleReset}
              className="rounded-md border border-line bg-surface px-3.5 py-2 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink"
            >
              Enviar otro comentario
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          <p className="text-sm leading-relaxed text-muted">
            ¿Encontraste un dato impreciso, falta algún filtro o tienes una sugerencia para LupaCop? Escríbenos aquí sin
            necesidad de crear cuenta.
          </p>

          <div className="space-y-1.5">
            <label htmlFor="site-feedback-comment" className="block text-xs font-medium text-ink-2">
              Tu comentario
            </label>
            <textarea
              id="site-feedback-comment"
              rows={5}
              maxLength={FEEDBACK_COMMENT_MAX}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Cuéntanos qué mejorarías, qué datos te gustaría ver o si encontraste algún error..."
              className="w-full resize-y rounded-md border border-line-strong bg-surface px-3 py-2 text-sm text-ink outline-none placeholder:text-subtle focus:border-accent/80 focus:shadow-[0_0_0_2px_var(--color-accent-soft)]"
            />
            <div className="flex items-center justify-between text-xs text-subtle">
              <span>Mínimo 3 caracteres · envío anónimo</span>
              <span className="num">
                {trimmedLen}/{FEEDBACK_COMMENT_MAX}
              </span>
            </div>
          </div>

          {error && (
            <p role="alert" className="rounded-md border border-danger/30 bg-danger-soft px-3 py-2 text-xs text-danger">
              {error}
            </p>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-line bg-surface px-3.5 py-2 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={!canSubmit}
              className="rounded-md bg-ink px-4 py-2 text-xs font-medium text-canvas transition-colors hover:bg-accent hover:text-accent-ink disabled:cursor-not-allowed disabled:opacity-45"
            >
              {submitting ? 'Enviando...' : 'Enviar comentarios'}
            </button>
          </div>
        </form>
      )}
    </Drawer>
  )
}
