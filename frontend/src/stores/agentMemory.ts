import type { ConversationContext } from '../api/aiAgent'

export interface Turn {
  question: string
  answer: string
  origin: string
  advice: boolean
  shared: boolean
  snapshot: ConversationContext | null
}
export interface Conversation {
  title: string
  turns: Turn[]
  context: ConversationContext | null
}

export const memoryKey = 'flowdesk.agent.v28'

export function readConversations(owner: number) {
  try {
    const saved = JSON.parse(sessionStorage.getItem(memoryKey) || 'null')
    if (saved?.owner === owner && Array.isArray(saved.items)) {
      return (saved.items as Conversation[]).filter(c =>
        typeof c?.title === 'string' && Array.isArray(c.turns) &&
        c.turns.every(t => typeof t?.question === 'string' && typeof t?.answer === 'string')
      ).slice(0, 10)
    }
  } catch { /* unavailable or malformed storage: use in-memory conversations */ }
  return []
}

export function saveConversations(owner: number, items: Conversation[]) {
  try {
    if (items.length) sessionStorage.setItem(memoryKey, JSON.stringify({ owner, items }))
    else clearConversations()
    return true
  } catch { return false }
}

export function clearConversations() {
  try { sessionStorage.removeItem(memoryKey) } catch { /* storage unavailable */ }
}
