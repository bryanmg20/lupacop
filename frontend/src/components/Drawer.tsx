import { X } from 'lucide-react'
import { useEffect, useId, useRef, type ReactNode } from 'react'

interface DrawerProps {
  open: boolean
  onClose: () => void
  title: ReactNode
  eyebrow?: ReactNode
  children: ReactNode
  footer?: ReactNode
}

/**
 * Side drawer built on native modal <dialog> (Modern Web Guidance: dialog).
 * Browser provides focus containment, Esc / back gesture, inert page and focus return.
 */
export function Drawer({ open, onClose, title, eyebrow, children, footer }: DrawerProps) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    else if (!open && dialog.open) dialog.close()
  }, [open])

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    const handleClose = () => onClose()
    dialog.addEventListener('close', handleClose)

    // Light-dismiss fallback where `closedby` is unsupported (Safari).
    let cleanupPointer = () => {}
    if (!('closedBy' in HTMLDialogElement.prototype)) {
      const outside = (e: PointerEvent) => {
        const r = dialog.getBoundingClientRect()
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
      }
      let pressedOutside = false
      const down = (e: PointerEvent) => {
        pressedOutside = outside(e)
      }
      const up = (e: PointerEvent) => {
        if (pressedOutside && outside(e)) dialog.close()
      }
      dialog.addEventListener('pointerdown', down)
      dialog.addEventListener('pointerup', up)
      cleanupPointer = () => {
        dialog.removeEventListener('pointerdown', down)
        dialog.removeEventListener('pointerup', up)
      }
    }
    return () => {
      dialog.removeEventListener('close', handleClose)
      cleanupPointer()
    }
  }, [onClose])

  return (
    <dialog ref={ref} className="drawer" aria-labelledby={titleId} {...({ closedby: 'any' } as object)}>
      <div className="flex h-full flex-col">
        <header className="flex items-start justify-between gap-4 border-b border-line px-6 py-5">
          <div className="min-w-0">
            {eyebrow && <div className="eyebrow mb-1.5">{eyebrow}</div>}
            <h1 id={titleId} className="text-lg leading-snug font-semibold text-ink">
              {title}
            </h1>
          </div>
          <button
            type="button"
            onClick={() => ref.current?.close()}
            className="grid size-9 shrink-0 place-items-center rounded-lg text-muted transition-colors hover:bg-surface-2 hover:text-ink"
            aria-label="Cerrar"
          >
            <X className="size-5" aria-hidden />
          </button>
        </header>
        <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>
        {footer && <footer className="border-t border-line px-6 py-4">{footer}</footer>}
      </div>
    </dialog>
  )
}
