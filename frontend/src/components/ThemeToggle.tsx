import { Moon, Sun } from 'lucide-react'
import { useColorScheme } from '../hooks/useColorScheme'

export function ThemeToggle() {
  const { resolved, isSystem, toggle } = useColorScheme()
  const next = resolved === 'dark' ? 'claro' : 'oscuro'
  return (
    <button
      type="button"
      onClick={toggle}
      className="grid size-9 place-items-center rounded-lg text-muted transition-colors hover:bg-surface-2 hover:text-ink"
      aria-label={`Cambiar a modo ${next}`}
      title={`Modo ${resolved === 'dark' ? 'oscuro' : 'claro'}${isSystem ? ' (sistema)' : ''} · cambiar a ${next}`}
    >
      {resolved === 'dark' ? <Moon className="size-[18px]" aria-hidden /> : <Sun className="size-[18px]" aria-hidden />}
    </button>
  )
}
