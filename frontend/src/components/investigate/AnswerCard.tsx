import { Check, Copy } from 'lucide-react'
import { motion } from 'motion/react'
import { Children, cloneElement, isValidElement, useState, type ReactNode } from 'react'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** Matches Colombian currency figures like `$1.234.567`, `$45,2 mil millones`, `COP 500.000`. */
const COP_REGEX = /(\$\s?\d[\d.,]*(?:\s?(?:mil\s+millones|millones|billones|mil|M|COP))?|\bCOP\s?\d[\d.,]*(?:\s?(?:mil\s+millones|millones|billones|mil))?)/gi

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

export function AnswerCard({ answer }: { answer: string }) {
  const [copied, setCopied] = useState(false)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(answer)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      /* clipboard denied */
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
        <button
          type="button"
          onClick={copy}
          className="no-print inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium text-muted transition-colors hover:bg-surface-2 hover:text-ink"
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

      <div className="prose-answer">
        <Markdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
          {answer}
        </Markdown>
      </div>

      <p className="mt-6 border-t border-line pt-3 text-xs text-subtle">
        Redactada con IA a partir de los datos de SECOP II. Revisa las cifras en los contratos y la tabla de abajo.
      </p>
    </motion.article>
  )
}
