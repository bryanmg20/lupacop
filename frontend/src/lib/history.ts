import { normalizeQuestion } from './api'
import type { AskResponse } from './types'

export interface HistoryEntry {
  id: string
  question: string
  askedAt: number
  response: AskResponse
}

const KEY = 'lupacop:history:v1'
const MAX_ENTRIES = 30
const EVENT = 'lupacop:history'

function safeParse(raw: string | null): HistoryEntry[] {
  if (!raw) return []
  try {
    const parsed = JSON.parse(raw) as unknown
    return Array.isArray(parsed) ? (parsed as HistoryEntry[]) : []
  } catch {
    return []
  }
}

let cache: HistoryEntry[] | null = null

export function readHistory(): HistoryEntry[] {
  if (cache) return cache
  try {
    cache = safeParse(localStorage.getItem(KEY))
  } catch {
    cache = []
  }
  return cache
}

function write(entries: HistoryEntry[]) {
  cache = entries
  try {
    localStorage.setItem(KEY, JSON.stringify(entries))
  } catch {
    // Quota exceeded or storage blocked: keep in-memory copy only.
  }
  window.dispatchEvent(new Event(EVENT))
}

export function findInHistory(question: string): HistoryEntry | undefined {
  const q = normalizeQuestion(question).toLowerCase()
  return readHistory().find((e) => normalizeQuestion(e.question).toLowerCase() === q)
}

export function saveToHistory(question: string, response: AskResponse): HistoryEntry {
  const q = normalizeQuestion(question)
  const entry: HistoryEntry = {
    id: crypto.randomUUID(),
    question: q,
    askedAt: Date.now(),
    response,
  }
  const rest = readHistory().filter((e) => normalizeQuestion(e.question).toLowerCase() !== q.toLowerCase())
  write([entry, ...rest].slice(0, MAX_ENTRIES))
  return entry
}

export function removeFromHistory(id: string) {
  write(readHistory().filter((e) => e.id !== id))
}

export function clearHistory() {
  write([])
}

export function subscribeHistory(cb: () => void): () => void {
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) {
      cache = null
      cb()
    }
  }
  window.addEventListener(EVENT, cb)
  window.addEventListener('storage', onStorage)
  return () => {
    window.removeEventListener(EVENT, cb)
    window.removeEventListener('storage', onStorage)
  }
}
