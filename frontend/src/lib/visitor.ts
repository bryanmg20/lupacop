/**
 * Anonymous returning-visitor token stored locally in the browser (no PII, no IPs).
 */

export const VISITOR_STORAGE_KEY = 'lupacop:visitor:v1'

let cachedVisitorId: string | null = null

function generateUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  const bytes = new Uint8Array(16)
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    crypto.getRandomValues(bytes)
  } else {
    for (let i = 0; i < bytes.length; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256)
    }
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

export function getVisitorId(): string {
  if (cachedVisitorId) return cachedVisitorId

  if (typeof localStorage !== 'undefined') {
    try {
      const existing = localStorage.getItem(VISITOR_STORAGE_KEY)?.trim()
      if (existing) {
        cachedVisitorId = existing
        return existing
      }
    } catch {
      /* storage unavailable */
    }
  }

  const generated = generateUuid()
  cachedVisitorId = generated

  if (typeof localStorage !== 'undefined') {
    try {
      localStorage.setItem(VISITOR_STORAGE_KEY, generated)
    } catch {
      /* quota exceeded or blocked */
    }
  }

  return generated
}

export function resetVisitorIdCacheForTest(): void {
  cachedVisitorId = null
}
