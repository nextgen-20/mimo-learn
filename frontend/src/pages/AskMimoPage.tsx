import { useEffect, useRef, useState } from 'react'
import {
  Bookmark,
  FileText,
  Image as ImageIcon,
  Mic,
  MicOff,
  Plus,
  Send,
  Sparkles,
} from 'lucide-react'
import { mimoApi } from '../api/client'
import { MimoMascot } from '../components/MimoMascot'
import type { ChatConversation, ChatMessage } from '../types/mimo'

interface AskMimoPageProps {
  studentGrade: string
}

const SUGGESTED_QUESTIONS = [
  'What is pollination?',
  'Explain linear equations in two variables',
  'What resources are available for Grade 5 Science?',
]

export function AskMimoPage({ studentGrade }: AskMimoPageProps) {
  const [conversations, setConversations] = useState<ChatConversation[]>([])
  const [activeConvId, setActiveConvId] = useState<number | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [attachment, setAttachment] = useState<{ name: string; type: string } | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const [listening, setListening] = useState(false)
  const [voiceNote, setVoiceNote] = useState<string | null>(null)
  const [savedNotice, setSavedNotice] = useState<string | null>(null)

  const imgInputRef = useRef<HTMLInputElement>(null)
  const pdfInputRef = useRef<HTMLInputElement>(null)

  const loadConversations = () => {
    mimoApi
      .getConversations()
      .then((res) => setConversations(res.conversations))
      .catch(() => {})
  }

  useEffect(() => {
    loadConversations()
  }, [])

  useEffect(() => {
    if (!activeConvId) {
      setMessages([])
      return
    }
    mimoApi
      .getMessages(activeConvId)
      .then((res) => setMessages(res.messages))
      .catch(() => {})
  }, [activeConvId])

  const handleFileChange = async (file: File | undefined, kind: 'image' | 'pdf') => {
    if (!file) return
    setUploadError(null)
    try {
      await mimoApi.validateUpload(file.name, file.size)
      setAttachment({ name: file.name, type: kind })
    } catch (err: any) {
      setUploadError(err.message || 'Invalid file upload')
    }
  }

  const toggleMic = () => {
    const SpeechRec =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition
    if (!SpeechRec) {
      setVoiceNote('Voice recognition is not supported in this browser; please type your question.')
      return
    }
    if (listening) {
      setListening(false)
      return
    }
    setVoiceNote(null)
    const rec = new SpeechRec()
    rec.lang = 'en-IN'
    rec.onresult = (e: any) => {
      const transcript = e.results?.[0]?.[0]?.transcript || ''
      if (transcript) setInput((prev) => (prev ? `${prev} ${transcript}` : transcript))
      setListening(false)
    }
    rec.onerror = () => {
      setListening(false)
      setVoiceNote('Microphone capture unavailable or denied.')
    }
    rec.onend = () => setListening(false)
    setListening(true)
    rec.start()
  }

  const sendQuestion = async (textOverride?: string) => {
    const q = (textOverride ?? input).trim()
    if (!q || sending) return
    setSending(true)
    setUploadError(null)
    setSavedNotice(null)
    try {
      const res = await mimoApi.askMimo({
        question: q,
        conversation_id: activeConvId,
        grade: studentGrade,
        attachment_name: attachment?.name || null,
        attachment_type: attachment?.type || null,
      })
      setActiveConvId(res.conversation_id)
      const msgsRes = await mimoApi.getMessages(res.conversation_id)
      setMessages(msgsRes.messages)
      setInput('')
      setAttachment(null)
      loadConversations()
    } catch (err: any) {
      setUploadError(err.message || 'Failed to send question')
    } finally {
      setSending(false)
    }
  }

  const handleSaveLast = async (m: ChatMessage) => {
    const idx = messages.findIndex((x) => x.id === m.id)
    const prevStudent = idx > 0 ? messages[idx - 1] : null
    await mimoApi.saveQuestion({
      grade: studentGrade,
      subject: m.sources[0]?.subject || 'General',
      chapter: m.sources[0]?.chapter || '',
      question: prevStudent?.content || 'Saved Mimo explanation',
      answer_summary: m.content.slice(0, 300),
      source_reference: m.sources[0]?.source_reference || m.response_kind,
    })
    setSavedNotice('Saved to My Learning!')
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
        <div>
          <h1 className="page-title">Ask Mimo</h1>
          <p className="muted">Your patient AI study companion · {studentGrade}</p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => {
            setActiveConvId(null)
            setMessages([])
            setAttachment(null)
          }}
        >
          <Plus size={17} />
          <span>New Conversation</span>
        </button>
      </div>

      <div className="classroom-grid">
        {/* Main Chat Area */}
        <div className="card chat-box" style={{ height: 'auto', minHeight: 500 }}>
          <div className="chat-messages">
            {messages.length === 0 ? (
              <div style={{ textAlign: 'center', padding: '24px 12px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
                <MimoMascot mood="explaining" size={92} />
                <h3 style={{ fontWeight: 900 }}>Hi! What would you like to understand today?</h3>
                <p className="muted" style={{ maxWidth: 440 }}>
                  I search your verified curriculum index first and clearly show source references whenever curriculum content is available.
                </p>
                <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'center', gap: 8, marginTop: 6 }}>
                  {SUGGESTED_QUESTIONS.map((sq) => (
                    <button
                      key={sq}
                      type="button"
                      className="btn btn-ghost"
                      style={{ minHeight: 36, fontSize: '0.84rem', padding: '6px 12px' }}
                      onClick={() => sendQuestion(sq)}
                    >
                      <Sparkles size={14} color="var(--primary)" />
                      <span>{sq}</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={`bubble ${m.role === 'student' ? 'bubble-student' : 'bubble-mimo'}`}
                >
                  {m.attachment_name && (
                    <div className="badge badge-blue" style={{ marginBottom: 6 }}>
                      Attached: {m.attachment_name}
                    </div>
                  )}
                  <div>{m.content}</div>
                  {m.role === 'mimo' && (
                    <div style={{ marginTop: 10, display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                      <span
                        className={`badge ${
                          m.response_kind === 'source_derived'
                            ? 'badge-mint'
                            : m.response_kind === 'ai_independent'
                            ? 'badge-purple'
                            : 'badge-yellow'
                        }`}
                      >
                        {m.response_kind === 'source_derived'
                          ? 'Verified Curriculum'
                          : m.response_kind === 'ai_independent'
                          ? 'Mimo Independent Explanation'
                          : 'Tutoring Unavailable / Pending'}
                      </span>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        style={{ minHeight: 28, padding: '2px 8px', fontSize: '0.75rem' }}
                        onClick={() => handleSaveLast(m)}
                      >
                        <Bookmark size={12} /> Save
                      </button>
                    </div>
                  )}
                  {m.sources.length > 0 && (
                    <div style={{ marginTop: 8, fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                      Sources:{' '}
                      {m.sources
                        .map((s) => `${s.chapter}${s.page_or_timestamp_ref ? ` (${s.page_or_timestamp_ref})` : ''}`)
                        .join('; ')}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>

          {(uploadError || voiceNote || savedNotice) && (
            <div style={{ marginBottom: 8, fontSize: '0.84rem', color: uploadError ? '#9C2454' : 'var(--primary)', fontWeight: 700 }}>
              {uploadError || voiceNote || savedNotice}
            </div>
          )}

          {attachment && (
            <div style={{ marginBottom: 8, display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className="badge badge-purple">Attached ({attachment.type}): {attachment.name}</span>
              <button
                type="button"
                className="btn btn-ghost"
                style={{ minHeight: 28, padding: '2px 8px', fontSize: '0.75rem' }}
                onClick={() => setAttachment(null)}
              >
                Remove
              </button>
            </div>
          )}

          {/* Input Bar */}
          <form
            onSubmit={(e) => {
              e.preventDefault()
              sendQuestion()
            }}
            style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', borderTop: '1px solid var(--border)', paddingTop: 12 }}
          >
            <input
              ref={imgInputRef}
              type="file"
              accept=".png,.jpg,.jpeg,.webp"
              hidden
              onChange={(e) => handleFileChange(e.target.files?.[0], 'image')}
            />
            <input
              ref={pdfInputRef}
              type="file"
              accept=".pdf"
              hidden
              onChange={(e) => handleFileChange(e.target.files?.[0], 'pdf')}
            />

            <button
              type="button"
              className="btn btn-ghost"
              style={{ padding: '0 12px' }}
              aria-label="Upload image"
              onClick={() => imgInputRef.current?.click()}
            >
              <ImageIcon size={18} />
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              style={{ padding: '0 12px' }}
              aria-label="Upload PDF"
              onClick={() => pdfInputRef.current?.click()}
            >
              <FileText size={18} />
            </button>
            <button
              type="button"
              className={`btn ${listening ? 'btn-primary' : 'btn-ghost'}`}
              style={{ padding: '0 12px' }}
              aria-label="Voice input"
              onClick={toggleMic}
            >
              {listening ? <MicOff size={18} /> : <Mic size={18} />}
            </button>

            <input
              type="text"
              className="input"
              style={{ flex: 1, minWidth: 160 }}
              placeholder="Ask Mimo a question..."
              value={input}
              onChange={(e) => setInput(e.target.value)}
            />
            <button type="submit" className="btn btn-primary" disabled={sending || !input.trim()}>
              <Send size={17} />
              <span>{sending ? 'Sending...' : 'Send'}</span>
            </button>
          </form>
        </div>

        {/* Conversation History */}
        <aside className="card">
          <h3 className="section-title">Conversation History</h3>
          {conversations.length === 0 ? (
            <p className="muted">No conversations yet. Ask Mimo your first question!</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {conversations.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  className={`mimo-nav-btn ${activeConvId === c.id ? 'active' : ''}`}
                  style={{ width: '100%', padding: '10px 12px' }}
                  onClick={() => setActiveConvId(c.id)}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 800, fontSize: '0.88rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {c.title}
                    </div>
                    <div style={{ fontSize: '0.74rem', opacity: 0.8 }}>{c.grade || studentGrade}</div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}
