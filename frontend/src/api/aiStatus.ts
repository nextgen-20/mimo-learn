import { MimoApiError } from './client'

/**
 * `/api/ask` answers HTTP 200 even when the AI provider fails; in that case
 * `response_kind` carries the gateway error code and `reply` is an error
 * sentence. The UI must not present that as a tutor answer.
 */
export type ReplyKind = 'curriculum' | 'ai' | 'unavailable'

export function classifyReply(responseKind: string): ReplyKind {
  if (responseKind === 'source_derived') return 'curriculum'
  if (responseKind === 'ai_independent') return 'ai'
  return 'unavailable'
}

export interface AiFailure {
  title: string
  detail: string
  retryable: boolean
}

/** Turn a gateway error code into something a student (or parent) can act on. */
export function explainAiFailure(code: string | undefined, fallbackDetail?: string): AiFailure {
  switch (code) {
    case 'quota_exhausted':
      return {
        title: 'The free AI quota has run out',
        detail: 'Mimo can’t answer new questions until the quota resets. Your lessons and saved progress still work.',
        retryable: false,
      }
    case 'rate_limited':
      return {
        title: 'Mimo is busy right now',
        detail: 'Too many questions at once. Wait a few seconds and send it again.',
        retryable: true,
      }
    case 'provider_not_configured':
    case 'missing_api_key':
    case 'invalid_base_url':
      return {
        title: 'The AI tutor isn’t set up on this server',
        detail: 'An administrator needs to add the AI provider settings. Nothing has been answered on Mimo’s behalf.',
        retryable: false,
      }
    case 'auth_failed':
      return {
        title: 'The AI provider rejected the server’s key',
        detail: 'An administrator needs to check the API key. This isn’t something you did.',
        retryable: false,
      }
    case 'timeout':
    case 'network_error':
      return {
        title: 'The AI service took too long',
        detail: 'It didn’t respond in time. Send the question again in a moment.',
        retryable: true,
      }
    case 'no_models_available':
    case 'no_free_models_available':
    case 'model_unavailable':
      return {
        title: 'No AI model is available right now',
        detail: 'The free models are all busy or offline. Try again shortly; lessons and progress are unaffected.',
        retryable: true,
      }
    case 'language_unsupported_by_model':
      return {
        title: 'That language isn’t available right now',
        detail: fallbackDetail || 'Try again in English, or pick another language.',
        retryable: true,
      }
    default:
      return {
        title: 'Mimo couldn’t answer just now',
        detail: fallbackDetail || 'The AI service didn’t respond. Please try again in a moment.',
        retryable: true,
      }
  }
}

/** Errors thrown by `request()` (network down, 4xx/5xx) as a displayable failure. */
export function failureFromError(err: unknown): AiFailure {
  if (err instanceof MimoApiError) return explainAiFailure(err.code, err.message)
  if (err instanceof TypeError) {
    return {
      title: 'Can’t reach Mimo’s server',
      detail: 'Check your connection. Your question is still in the box so you can resend it.',
      retryable: true,
    }
  }
  return explainAiFailure(undefined, err instanceof Error ? err.message : undefined)
}
