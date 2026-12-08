import { ArrowRight, CornerDownLeft, LoaderCircle, Search } from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { QUESTION_MAX, QUESTION_MIN, normalizeQuestion, validateQuestion } from '../lib/api'

interface SearchBarProps {
  initialValue?: string
  onSubmit: (question: string) => void
  loading?: boolean
  disabled?: boolean
  size?: 'hero' | 'compact'
  autoFocus?: boolean
  placeholder?: string
}

export function SearchBar({
  initialValue = '',
  onSubmit,
  loading = false,
  disabled = false,
  size = 'hero',
  autoFocus = false,
  placeholder = 'Ej: ¿Cuáles son los 5 departamentos con mayor valor contratado en 2026?',
}: SearchBarProps) {
  const [value, setValue] = useState(initialValue)
  const [touched, setTouched] = useState(false)
  const ref = useRef<HTMLTextAreaElement>(null)
  const errorId = useId()
  const counterId = useId()

  // Sync when navigating between expedientes.
  const [prevInitial, setPrevInitial] = useState(initialValue)
  if (prevInitial !== initialValue) {
    setPrevInitial(initialValue)
    setValue(initialValue)
    setTouched(false)
  }

  // Auto-grow textarea (field-sizing fallback).
  useEffect(() => {
    const el = ref.current
    if (!el || CSS.supports('field-sizing', 'content')) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [value])

  // "/" or Ctrl/⌘+K focuses the search box from anywhere.
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      const typing = target?.closest('input, textarea, select, [contenteditable="true"]')
      if ((e.key === '/' && !typing) || ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k')) {
        e.preventDefault()
        ref.current?.focus()
        ref.current?.select()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const normalized = normalizeQuestion(value)
  const error = validateQuestion(value)
  const showError = touched && error !== null
  const canSubmit = !loading && !disabled && normalized.length >= QUESTION_MIN && normalized.length <= QUESTION_MAX

  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    setTouched(true)
    if (!canSubmit) return
    onSubmit(normalized)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
    if (e.key === 'Escape') ref.current?.blur()
  }

  const hero = size === 'hero'
  const nearLimit = normalized.length > QUESTION_MAX * 0.8

  return (
    <form
      onSubmit={submit}
      role="search"
      aria-label="Preguntar a LupaCop"
      className="w-full"
      style={{ viewTransitionName: 'search-box' }}
    >
      <div
        className={`group relative flex items-center gap-3 rounded-xl border transition-[border-color,box-shadow,background-color] duration-200 focus-within:border-accent/70 focus-within:shadow-[0_0_0_3px_var(--color-accent-soft)] ${
          showError ? 'border-danger/60' : hero ? 'border-line-strong/80' : 'border-line-strong'
        } ${
          hero
            ? 'bg-canvas/75 p-2 pl-4 backdrop-blur-xl ring-1 ring-inset ring-ink/[0.04] shadow-[0_12px_40px_-16px_rgba(0,0,0,0.45)] focus-within:bg-surface/95'
            : 'bg-surface p-2 pl-4'
        }`}
      >
        <Search
          className={`shrink-0 text-subtle transition-colors group-focus-within:text-accent ${hero ? 'size-[18px]' : 'size-4'}`}
          aria-hidden
        />
        <label htmlFor={`${counterId}-q`} className="sr-only-live">
          Pregunta sobre contratación pública
        </label>
        <textarea
          id={`${counterId}-q`}
          ref={ref}
          rows={1}
          value={value}
          autoFocus={autoFocus}
          onChange={(e) => setValue(e.target.value)}
          onBlur={() => normalized.length > 0 && setTouched(true)}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          maxLength={QUESTION_MAX + 200}
          disabled={disabled}
          aria-invalid={showError || undefined}
          aria-describedby={showError ? errorId : nearLimit ? counterId : undefined}
          enterKeyHint="search"
          spellCheck
          className={`max-h-48 min-h-0 flex-1 resize-none bg-transparent text-ink outline-none placeholder:text-subtle [field-sizing:content] ${
            hero ? 'py-2 text-base leading-relaxed sm:text-[1.05rem]' : 'py-1.5 text-[0.95rem] leading-relaxed'
          }`}
        />
        <button
          type="submit"
          disabled={!canSubmit}
          className={`inline-flex shrink-0 items-center gap-2 rounded-lg font-medium transition-all disabled:cursor-not-allowed disabled:opacity-40 ${
            hero
              ? 'h-10 bg-accent px-4 text-sm text-accent-ink hover:bg-accent-strong disabled:hover:bg-accent'
              : 'h-9 bg-ink px-3.5 text-sm text-canvas hover:bg-accent hover:text-accent-ink disabled:hover:bg-ink disabled:hover:text-canvas'
          }`}
        >
          {loading ? (
            <>
              <LoaderCircle className="size-4 animate-spin" aria-hidden />
              <span>Investigando</span>
            </>
          ) : (
            <>
              <span>Investigar</span>
              <ArrowRight className="size-4" aria-hidden />
            </>
          )}
        </button>
      </div>
      <div className="mt-2 flex min-h-5 items-center justify-between gap-4 px-2 text-xs">
        <span id={errorId} className="text-danger" role={showError ? 'alert' : undefined}>
          {showError ? error : ''}
        </span>
        <span className="flex items-center gap-3 text-subtle">
          {nearLimit && (
            <span id={counterId} className={`num ${normalized.length > QUESTION_MAX ? 'text-danger' : ''}`}>
              {normalized.length}/{QUESTION_MAX}
            </span>
          )}
          {hero && (
            <span className="hidden items-center gap-1.5 sm:flex">
              <kbd className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[10px]">
                <CornerDownLeft className="inline size-2.5" aria-hidden /> Enter
              </kbd>
              investigar
              <kbd className="ml-2 rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[10px]">/</kbd>
              enfocar
            </span>
          )}
        </span>
      </div>
    </form>
  )
}
