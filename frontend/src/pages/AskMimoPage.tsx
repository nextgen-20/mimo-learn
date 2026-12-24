import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Bookmark,
  FileText,
  Image as ImageIcon,
  Mic,
  MicOff,
  Plus,
  RotateCcw,
  Send,
  Sparkles,
  X,
} from 'lucide-react'
import { mimoApi } from '../api/client'
import { classifyReply, explainAiFailure, failureFromError, type AiFailure } from '../api/aiStatus'
import { MimoMascot } from '../components/MimoMascot'
import { RichText } from '../components/RichText'
import type { ChatConversation, ChatMessage, LLMStatus } from '../types/mimo'

interface AskMimoPageProps {
  studentGrade: string
}

const STARTERS = [
  'What is pollination?',
  'Explain linear equations in two variables',
  'Why does the Moon have phases?',
]

// Actions on the previous answer. Each one is sent to the real tutor; none are canned replies.
const FOLLOW_UPS = ['Explain it more simply', 'Give me an example', 'Quiz me on this']

const LANGUAGES = ['English', 'Hindi', 'Tamil', 'Telugu', 'Marathi', 'Bengali', 'Kannada', 'Gujarati']

export function AskMimoPage({ studentGrade }: AskMimoPageProps) {
  const [conversations, setConversations] = useState<ChatConversation[]>([])
  const [activeConvId, setActiveConvId] = useState<number | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null)
  const [input, setInput] = useState('')
  const [language, setLanguage] = useState<string>('')
  const [attachment, setAttachment] = useState<{ name: string; type: string } | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [failure, setFailure] = useState<AiFailure | null>(null)
  const [lastQuestion, setLastQuestion] = useState<string>('')
  const [sending, setSending] = useState(false)
  const [listening, setListening] = useState(false)
  const [llm, setLlm] = useState<LLMStatus | null>(null)

  const imgInputRef = useRef<HTMLInputElement>(null)
  const pdfInputRef = useRef<HTMLInputElement>(null)
  const threadRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  const loadConversations = () => {
    mimoApi.getConversations().then((res) => setConversations(res.conversations)).catch(() => {})
  }

  useEffect(() => {
    loadConversations()
    mimoApi.getLlmStatus().then(setLlm).catch(() => {})
  }, [])

  useEffect(() => {
    if (!activeConvId) {
      setMessages([])
      return
    }
    mimoApi.getMessages(activeConvId).then((res) => setMessages(res.messages)).catch(() => {})
  }, [activeConvId])

  // Keep the newest message in view.
  useLayoutEffect(() => {
    const el = threadRef.current
    if (el) el.scrollTo({ top: el.scrollHeight })
  }, [messages.length, pendingQuestion, failure])

  // Grow the composer with its content, up to the CSS max-height.
  useLayoutEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [input])

  const handleFileChange = async (file: File | undefined, kind: 'image' | 'pdf') => {
    if (!file) return
    setNotice(null)
    try {
      await mimoApi.validateUpload(file.name, file.size)
      setAttachment({ name: file.name, type: kind })
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'That file can’t be attached.')
    }
  }

  const toggleMic = () => {
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition
    if (!SpeechRec) {
      setNotice('Voice input isn’t supported in this browser. Please type your question.')
      return
    }
    if (listening) {
      setListening(false)
      return
    }
    setNotice(null)
    const rec = new SpeechRec()
    rec.lang = 'en-IN'
    rec.onresult = (e: any) => {
      const transcript = e.results?.[0]?.[0]?.transcript || ''
      if (transcript) setInput((prev) => (prev ? `${prev} ${transcript}` : transcript))
      setListening(false)
    }
    rec.onerror = () => {
      setListening(false)
      setNotice('The microphone is unavailable or permission was denied.')
    }
    rec.onend = () => setListening(false)
    setListening(true)
    rec.start()
  }

  const sendQuestion = async (textOverride?: string) => {
    const q = (textOverride ?? input).trim()
    if (!q || sending) return
    setSending(true)
    setNotice(null)
    setFailure(null)
    setLastQuestion(q)
    setPendingQuestion(q)
    if (textOverride === undefined) setInput('')
    try {
      const res = await mimoApi.askMimo({
        question: q,
        conversation_id: activeConvId,
        grade: studentGrade,
        preferred_language: language || undefined,
        attachment_name: attachment?.name || null,
        attachment_type: attachment?.type || null,
      })
      setActiveConvId(res.conversation_id)
      const msgsRes = await mimoApi.getMessages(res.conversation_id)
      setMessages(msgsRes.messages)
      setAttachment(null)
      loadConversations()
    } catch (err) {
      // Request itself failed: nothing was answered, so say so and give the text back.
      setFailure(failureFromError(err))
      if (textOverride === undefined) setInput(q)
    } finally {
      setPendingQuestion(null)
      setSending(false)
    }
  }

  const handleSave = async (m: ChatMessage) => {
    const idx = messages.findIndex((x) => x.id === m.id)
    const prevStudent = idx > 0 ? messages[idx - 1] : null
    try {
      await mimoApi.saveQuestion({
        grade: studentGrade,
        subject: m.sources[0]?.subject || 'General',
        chapter: m.sources[0]?.chapter || '',
        question: prevStudent?.content || 'Saved Mimo explanation',
        answer_summary: m.content.slice(0, 300),
        source_reference: m.sources[0]?.source_reference || m.response_kind,
      })
      setNotice('Saved to My Learning.')
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Could not save that explanation.')
    }
  }

  const newConversation = () => {
    setActiveConvId(null)
    setMessages([])
    setAttachment(null)
    setFailure(null)
    setNotice(null)
  }

  const lastMessage = messages[messages.length - 1]
  const lastAnswered = lastMessage && lastMessage.role === 'mimo' && classifyReply(lastMessage.response_kind) !== 'unavailable'
  const aiDown = llm !== null && !llm.available

  return (
    <div className="ask-page">
      <div className="page-head">
        <div>
          <h1 className="page-title">Ask Mimo</h1>
          <p className="muted">Answers start from your curriculum when it covers the question · {studentGrade}</p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <label className="muted" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            Reply in
            <select className="select" style={{ width: 'auto', minHeight: 36 }} value={language} onChange={(e) => setLanguage(e.target.value)}>
              <option value="">Auto</option>
              {LANGUAGES.map((l) => <option key={l} value={l}>{l}</option>)}
            </select>
          </label>
          <button type="button" className="btn btn-secondary btn-sm" onClick={newConversation}>
            <Plus size={15} aria-hidden="true" /> New chat
          </button>
        </div>
      </div>

      {aiDown && (
        <div className="alert alert-warn" role="status">
          <AlertCircle size={16} aria-hidden="true" />
          <span>
            {llm?.configured
              ? 'The AI tutor is temporarily unavailable. Curriculum excerpts may still appear for questions your books cover.'
              : 'The AI tutor isn’t configured on this server, so only curriculum excerpts can be shown.'}
          </span>
        </div>
      )}

      <div className="tutor-layout">
        <aside className="tutor-history" aria-label="Conversation history">
          <div className="eyebrow" style={{ padding: '0 12px 6px' }}>History</div>
          {conversations.length === 0 ? (
            <p className="muted" style={{ padding: '0 12px' }}>Your conversations will appear here.</p>
          ) : (
            conversations.map((c) => (
              <button key={c.id} type="button" className={`history-item ${activeConvId === c.id ? 'active' : ''}`} aria-current={activeConvId === c.id ? 'true' : undefined} onClick={() => setActiveConvId(c.id)}>
                <strong>{c.title}</strong>
                <small>{c.grade || studentGrade}</small>
              </button>
            ))
          )}
        </aside>

        <section className="tutor-main" aria-label="Conversation">
          <div className="tutor-thread" ref={threadRef} aria-live="polite">
            {messages.length === 0 && !pendingQuestion ? (
              <div className="tutor-empty">
                <MimoMascot mood="explaining" size={84} />
                <h2 style={{ fontSize: '1.15rem' }}>What would you like to understand?</h2>
                <p className="muted">Ask about any chapter, or paste a problem you’re stuck on. Math and code are formatted properly.</p>
                <div className="starter-grid">
                  {STARTERS.map((sq) => (
                    <button key={sq} type="button" className="starter" onClick={() => sendQuestion(sq)}>
                      <Sparkles size={15} color="var(--primary)" aria-hidden="true" /> {sq}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <>
                {messages.map((m) => {
                  if (m.role === 'student') {
                    return (
                      <div key={m.id} className="msg msg-user">
                        <div className="msg-body">
                          {m.attachment_name && <div className="badge badge-blue" style={{ marginBottom: 6 }}>Attached: {m.attachment_name}</div>}
                          <div>{m.content}</div>
                        </div>
                      </div>
                    )
                  }
                  const kind = classifyReply(m.response_kind)
                  const f = kind === 'unavailable' ? explainAiFailure(m.response_kind) : null
                  return (
                    <div key={m.id} className="msg msg-mimo">
                      <div className="msg-avatar"><MimoMascot mood="teaching" size={34} /></div>
                      <div className="msg-body">
                        {f ? (
                          <div className="alert alert-warn" role="status">
                            <AlertCircle size={16} aria-hidden="true" />
                            <div>
                              <strong>{f.title}</strong>
                              <div style={{ marginTop: 2 }}>{f.detail}</div>
                            </div>
                          </div>
                        ) : (
                          <RichText text={m.content} />
                        )}
                        {!f && (
                          <div className="msg-meta">
                            <span className={`badge ${kind === 'curriculum' ? 'badge-mint' : 'badge-purple'}`}>
                              {kind === 'curriculum' ? 'From your curriculum' : 'Mimo’s explanation'}
                            </span>
                            <button type="button" className="btn btn-ghost btn-sm" onClick={() => handleSave(m)}>
                              <Bookmark size={13} aria-hidden="true" /> Save
                            </button>
                          </div>
                        )}
                        {m.sources.length > 0 && (
                          <div className="msg-sources">
                            Sources: {m.sources.map((s) => `${s.chapter}${s.page_or_timestamp_ref ? ` (${s.page_or_timestamp_ref})` : ''}`).join('; ')}
                          </div>
                        )}
                      </div>
                    </div>
                  )
                })}

                {pendingQuestion && (
                  <>
                    <div className="msg msg-user"><div className="msg-body">{pendingQuestion}</div></div>
                    <div className="msg msg-mimo" role="status" aria-label="Mimo is thinking">
                      <div className="msg-avatar"><MimoMascot mood="thinking" size={34} /></div>
                      <div className="msg-body"><div className="typing"><i /><i /><i /></div></div>
                    </div>
                  </>
                )}

                {failure && (
                  <div className="alert alert-error" role="alert">
                    <AlertCircle size={16} aria-hidden="true" />
                    <div style={{ flex: 1 }}>
                      <strong>{failure.title}</strong>
                      <div style={{ marginTop: 2 }}>{failure.detail}</div>
                      {failure.retryable && lastQuestion && (
                        <button type="button" className="btn btn-ghost btn-sm" style={{ marginTop: 8 }} onClick={() => sendQuestion(lastQuestion)} disabled={sending}>
                          <RotateCcw size={13} aria-hidden="true" /> Try again
                        </button>
                      )}
                    </div>
                  </div>
                )}

                {lastAnswered && !pendingQuestion && !sending && (
                  <div className="followups" aria-label="Follow-up actions" style={{ marginLeft: 46 }}>
                    {FOLLOW_UPS.map((f) => (
                      <button key={f} type="button" className="followup-chip" onClick={() => sendQuestion(f)}>{f}</button>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>

          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault()
              sendQuestion()
            }}
          >
            {notice && <div className="muted" role="status" style={{ color: 'var(--secondary)' }}>{notice}</div>}
            {attachment && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span className="badge badge-purple">Attached ({attachment.type}): {attachment.name}</span>
                <button type="button" className="btn btn-ghost btn-sm btn-icon" onClick={() => setAttachment(null)} aria-label="Remove attachment"><X size={14} aria-hidden="true" /></button>
              </div>
            )}
            <div className="composer-row">
              <input ref={imgInputRef} type="file" accept=".png,.jpg,.jpeg,.webp" hidden onChange={(e) => handleFileChange(e.target.files?.[0], 'image')} />
              <input ref={pdfInputRef} type="file" accept=".pdf" hidden onChange={(e) => handleFileChange(e.target.files?.[0], 'pdf')} />
              <button type="button" className="btn btn-ghost btn-icon" aria-label="Attach image" onClick={() => imgInputRef.current?.click()}><ImageIcon size={18} aria-hidden="true" /></button>
              <button type="button" className="btn btn-ghost btn-icon" aria-label="Attach PDF" onClick={() => pdfInputRef.current?.click()}><FileText size={18} aria-hidden="true" /></button>
              <button type="button" className={`btn btn-icon ${listening ? 'btn-primary' : 'btn-ghost'}`} aria-label={listening ? 'Stop voice input' : 'Voice input'} aria-pressed={listening} onClick={toggleMic}>
                {listening ? <MicOff size={18} aria-hidden="true" /> : <Mic size={18} aria-hidden="true" />}
              </button>
              <label className="sr-only" htmlFor="ask-input">Ask Mimo a question</label>
              <textarea
                id="ask-input"
                ref={textareaRef}
                className="input"
                rows={1}
                placeholder="Ask Mimo a question…  (Enter to send, Shift+Enter for a new line)"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault()
                    sendQuestion()
                  }
                }}
              />
              <button type="submit" className="btn btn-primary" disabled={sending || !input.trim()}>
                <Send size={16} aria-hidden="true" /> <span>{sending ? 'Asking…' : 'Send'}</span>
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  )
}
