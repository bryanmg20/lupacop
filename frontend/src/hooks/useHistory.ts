import { useSyncExternalStore } from 'react'
import { readHistory, subscribeHistory } from '../lib/history'

export function useHistory() {
  return useSyncExternalStore(subscribeHistory, readHistory, () => [])
}
