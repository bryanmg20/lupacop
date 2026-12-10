import { Check, Copy, Link2, ThumbsDown, ThumbsUp } from 'lucide-react'
import { motion } from 'motion/react'
import { Children, cloneElement, isValidElement, useState, type FormEvent, type ReactNode } from 'react'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { FEEDBACK_COMMENT_MAX, sendFeedback } from '../../lib/api'

/** Matches Colombian currency figures like `$1.234.567`, `$45,2 mil millones`, `COP 500.000`. */
const COP_REGEX = /(\$\s?\d[\d.,]*(?:\s?(?:mil\s+millones|millones|billones|mil|M|COP))?|\bCOP\s?\d[\d.,]*(?:\s?(?:mil\s+millones|millones|billones|mil))?)/gi

interface SavedVoteState {
  vote: 'up' | 'down'
  commentSent: boolean
}

const votedAnswers = new Map<string, SavedVoteState>()

function highlightCopText(text: string): ReactNode {
  const parts = text.split(COP_REGEX)
  if (parts.length === 1) return text
  return parts.map((part, idx) =>
    idx % 2 === 1 ? <mark key={idx}>{part}</mark> : part,
  )
}

function decorateChildren(children: ReactNode): ReactNode {
  return Children.map(children, (child) => {
    if (typeof child === 'string') return highlightCopText(child)
    if (isValidElement<{ children?: ReactNode }>(child)) {
      if (child.type === 'code' || child.type === 'pre' || child.type === 'a') return child
      if (child.props.children) {
        return cloneElement(child, undefined, decorateChildren(child.props.children))
      }
    }
    return child
  })
}

const markdownComponents: Components = {
  p: ({ children }) => <p>{decorateChildren(children)}</p>,
  li: ({ children }) => <li>{decorateChildren(children)}</li>,
  strong: ({ children }) => <strong>{decorateChildren(children)}</strong>,
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  ),
}

export function AnswerCard({
  answer,
  queryId,
  shareUrl,
}: {
  answer: string
  queryId?: string | null
  shareUrl?: string
}) {
  const [copied, setCopied] = useState(false)
  const [copiedLink, setCopiedLink] = useState(false)
  const initialSaved = queryId ? votedAnswers.get(queryId) : undefined
  const [prevQueryId, setPrevQueryId] = useState(queryId)
  const [vote, setVote] = useState<'up' | 'down' | null>(() => initialSaved?.vote ?? null)
  const [showCommentBox, setShowCommentBox] = useState(false)
  const [comment, setComment] = useState('')
  const [commentSent, setCommentSent] = useState(() => initialSaved?.commentSent ?? false)
  const [submittingVote, setSubmittingVote] = useState(false)
  const [submittingComment, setSubmittingComment] = useState(false)
  const [feedbackError, setFeedbackError] = useState<string | null>(null)

  if (prevQueryId !== queryId) {
    const saved = queryId ? votedAnswers.get(queryId) : undefined
    setPrevQueryId(queryId)
    setCopiedLink(false)
    setVote(saved?.vote ?? null)
    setShowCommentBox(false)
    setComment('')
    setCommentSent(saved?.commentSent ?? false)
    setSubmittingVote(false)
    setSubmittingComment(false)
    setFeedbackError(null)
  }

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(answer)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      /* clipboard denied */
    }
  }

  const copyShareUrl = async () => {
    if (!shareUrl) return
    try {
      await navigator.clipboard.writeText(shareUrl)
      setCopiedLink(true)
      window.setTimeout(() => setCopiedLink(false), 1800)
    } catch {
      /* clipboard denied */
    }
  }

  const handleVote = async (selected: 'up' | 'down') => {
    if (!queryId || vote !== null || submittingVote) return
    setSubmittingVote(true)
    setFeedbackError(null)
    try {
      await sendFeedback({ query_id: queryId, vote: selected })
      votedAnswers.set(queryId, { vote: selected, commentSent: false })
      setVote(selected)
      setShowCommentBox(selected === 'down')
    } catch {
      setFeedbackError('No pudimos guardar tu valoración. Intenta de nuevo.')
    } finally {
      setSubmittingVote(false)
    }
  }

  const handleCommentSubmit = async (e: FormEvent) => {
    e.preventDefault()
    const trimmed = comment.trim()
    if (!queryId || !vote || !trimmed || submittingComment || commentSent) return
    setSubmittingComment(true)
    setFeedbackError(null)
    try {
      await sendFeedback({ query_id: queryId, vote, comment: trimmed })
      votedAnswers.set(queryId, { vote, commentSent: true })
      setCommentSent(true)
      setShowCommentBox(false)
    } catch {
      setFeedbackError('No pudimos enviar tu comentario. Intenta de nuevo.')
    } finally {
      setSubmittingComment(false)
    }
  }

  return (
    <motion.article
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      aria-labelledby="answer-heading"
      className="card p-6 sm:p-8"
    >
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2 id="answer-heading" className="eyebrow">
          Respuesta
        </h2>
        <div className="no-print flex items-center gap-1.5">
          {shareUrl && (
            <button
              type="button"
              onClick={copyShareUrl}
              className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium text-muted transition-colors hover:bg-surface-2 hover:text-ink"
            >
              {copiedLink ? (
                <>
                  <Check className="size-3.5 text-ok" aria-hidden="true" /> Enlace copiado
                </>
              ) : (
                <>
                  <Link2 className="size-3.5" aria-hidden="true" /> Copiar enlace
                </>
              )}
            </button>
          )}
          <button
            type="button"
            onClick={copy}
            className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium text-muted transition-colors hover:bg-surface-2 hover:text-ink"
          >
            {copied ? (
              <>
                <Check className="size-3.5 text-ok" aria-hidden="true" /> Copiada
              </>
            ) : (
              <>
                <Copy className="size-3.5" aria-hidden="true" /> Copiar
              </>
            )}
          </button>
        </div>
      </div>

      <div className="prose-answer">
        <Markdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
          {answer}
        </Markdown>
      </div>

      <div className="mt-6 space-y-3 border-t border-line pt-3">
        <p className="text-xs text-subtle">
          Redactada con IA a partir de los datos de SECOP II. Revisa las cifras en los contratos y la tabla de abajo.
        </p>

        {queryId && (
          <div className="no-print space-y-2.5">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <span>¿Te fue útil esta respuesta?</span>
              <div className="inline-flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => handleVote('up')}
                  disabled={vote !== null || submittingVote}
                  aria-label="Respuesta útil"
                  aria-pressed={vote === 'up'}
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 transition-colors ${
                    vote === 'up'
                      ? 'border-ok/40 bg-ok-soft text-ok'
                      : 'border-line bg-surface text-muted hover:bg-surface-2 hover:text-ink disabled:cursor-default disabled:opacity-50'
                  }`}
                >
                  <ThumbsUp className="size-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => handleVote('down')}
                  disabled={vote !== null || submittingVote}
                  aria-label="Respuesta incompleta o incorrecta"
                  aria-pressed={vote === 'down'}
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 transition-colors ${
                    vote === 'down'
                      ? 'border-warn/40 bg-warn-soft text-warn'
                      : 'border-line bg-surface text-muted hover:bg-surface-2 hover:text-ink disabled:cursor-default disabled:opacity-50'
                  }`}
                >
                  <ThumbsDown className="size-3.5" aria-hidden="true" />
                </button>
              </div>

              {vote !== null && !commentSent && (
                <span className="text-subtle">
                  {vote === 'up' ? '¡Gracias por tu valoración!' : 'Gracias por avisarnos.'}
                  {vote === 'up' && !showCommentBox && (
                    <button
                      type="button"
                      onClick={() => setShowCommentBox(true)}
                      className="ml-2 font-medium text-ink-2 underline decoration-line-strong underline-offset-2 hover:text-accent"
                    >
                      Agregar comentario
                    </button>
                  )}
                </span>
              )}

              {commentSent && <span className="font-medium text-ok">Gracias por tu comentario</span>}
            </div>

            {showCommentBox && vote !== null && !commentSent && (
              <form onSubmit={handleCommentSubmit} className="space-y-2 rounded-lg border border-line bg-surface-2 p-3">
                <label htmlFor={`answer-feedback-${queryId}`} className="block text-xs font-medium text-ink-2">
                  ¿Qué falló o qué faltó? <span className="font-normal text-subtle">(opcional)</span>
                </label>
                <textarea
                  id={`answer-feedback-${queryId}`}
                  rows={2}
                  maxLength={FEEDBACK_COMMENT_MAX}
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="Ej: Faltó incluir contratos del 2026 o el filtro por departamento..."
                  className="w-full resize-none rounded-md border border-line bg-surface px-2.5 py-1.5 text-xs text-ink outline-none focus:border-accent/80"
                />
                <div className="flex items-center justify-between gap-2">
                  <span className="num text-[11px] text-subtle">
                    {comment.trim().length}/{FEEDBACK_COMMENT_MAX}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setShowCommentBox(false)}
                      className="rounded-md px-2.5 py-1 text-xs text-muted hover:bg-surface hover:text-ink"
                    >
                      Cerrar
                    </button>
                    <button
                      type="submit"
                      disabled={comment.trim().length === 0 || submittingComment}
                      className="rounded-md bg-ink px-3 py-1 text-xs font-medium text-canvas transition-colors hover:bg-accent hover:text-accent-ink disabled:cursor-not-allowed disabled:opacity-45"
                    >
                      {submittingComment ? 'Enviando...' : 'Enviar comentario'}
                    </button>
                  </div>
                </div>
              </form>
            )}

            {feedbackError && (
              <p role="alert" className="text-xs text-danger">
                {feedbackError}
              </p>
            )}
          </div>
        )}
      </div>
    </motion.article>
  )
}
