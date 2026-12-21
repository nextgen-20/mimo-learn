import { useEffect, useState } from 'react'
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  List,
  Lock,
  MessageSquare,
  Pause,
  Play,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Volume2,
} from 'lucide-react'
import { mimoApi } from '../api/client'
import { ChapterJourneyPlayer } from '../components/ChapterJourneyPlayer'
import { MimoMascot } from '../components/MimoMascot'
import { ResourceIcon } from '../components/ResourceIcon'
import { SlideRenderer } from '../components/SlideRenderer'
import { WhiteboardRenderer } from '../components/WhiteboardRenderer'
import { ttsEngine, type TtsVoiceInfo } from '../tts/ttsEngine'
import type {
  ChapterLesson,
  ChapterOutline,
  LessonSession,
  LessonSlide,
  LLMStatus,
  NavTab,
  ResourceItem,
  SlideAttempt,
  WhiteboardPayload,
} from '../types/mimo'

interface ClassroomPageProps {
  session: LessonSession | null
  outline: ChapterOutline | null
  onSessionUpdated: (sess: LessonSession) => void
  onNavigate: (tab: NavTab) => void
}

export function ClassroomPage({
  session,
  outline,
  onSessionUpdated,
  onNavigate,
}: ClassroomPageProps) {
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [outlineOpen, setOutlineOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const [qaLog, setQaLog] = useState<Array<{ q: string; a: string }>>([])
  const [asking, setAsking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [resources, setResources] = useState<ResourceItem[]>([])
  const [llmStatus, setLlmStatus] = useState<LLMStatus | null>(null)

  const [lesson, setLesson] = useState<ChapterLesson | null>(null)
  const [slides, setSlides] = useState<LessonSlide[]>([])
  const [attempts, setAttempts] = useState<Record<number, SlideAttempt>>({})
  const [generatingLesson, setGeneratingLesson] = useState(false)
  const [providerNotice, setProviderNotice] = useState<string | null>(null)
  const [liveVisual, setLiveVisual] = useState<WhiteboardPayload | null>(null)
  const [visualLoading, setVisualLoading] = useState(false)
  const [visualError, setVisualError] = useState<string | null>(null)
  const [savedSlideIndex, setSavedSlideIndex] = useState<number | null>(null)
  const [hintText, setHintText] = useState<string | null>(null)
  const [activeLang, setActiveLang] = useState<string>('English')
  const [classroomView, setClassroomView] = useState<'journey' | 'slides'>('journey')

  // TTS state
  const [ttsState, setTtsState] = useState<'idle' | 'playing' | 'paused'>('idle')
  const [activeSentence, setActiveSentence] = useState<number | null>(null)
  const [ttsError, setTtsError] = useState<string | null>(null)
  const [voices, setVoices] = useState<TtsVoiceInfo[]>([])
  const [selectedVoice, setSelectedVoice] = useState<string>('')
  const [speechRate, setSpeechRate] = useState<number>(1.0)

  useEffect(() => {
    mimoApi.getLlmStatus().then(setLlmStatus).catch(() => {})
    const unsub = ttsEngine.subscribeVoices(() => {
      setVoices(ttsEngine.getVoices(activeLang))
    })
    return () => {
      unsub()
      ttsEngine.stop()
    }
  }, [activeLang])

  useEffect(() => {
    if (session?.preferred_language) setActiveLang(session.preferred_language)
  }, [session?.id, session?.preferred_language])

  const loadOrGenerateSlides = (sessionId: number) => {
    setGeneratingLesson(true)
    setProviderNotice(null)
    mimoApi
      .generateSlideLesson(sessionId)
      .then((bundle) => {
        setLesson(bundle.lesson)
        setSlides(bundle.slides)
        setAttempts(bundle.attempts)
        onSessionUpdated(bundle.session)
      })
      .catch((err) => {
        setProviderNotice(err.message || 'AI Teaching Engine is currently unavailable.')
      })
      .finally(() => setGeneratingLesson(false))
  }

  useEffect(() => {
    if (!session) {
      setResources([])
      setLesson(null)
      setSlides([])
      return
    }
    mimoApi
      .getChapterDetail(
        session.grade,
        session.subject,
        session.book,
        session.chapter,
        session.chapter_number
      )
      .then((res) => setResources(res.resources))
      .catch(() => setResources([]))

    if (classroomView !== 'slides') return
    mimoApi
      .getSlideClassroom(session.id)
      .then((bundle) => {
        setLesson(bundle.lesson)
        setSlides(bundle.slides)
        setAttempts(bundle.attempts)
        if (!bundle.lesson || bundle.slides.length === 0) {
          loadOrGenerateSlides(session.id)
        }
      })
      .catch(() => {})
  }, [session?.id, classroomView])

  if (!session || !outline) {
    return (
      <div className="card" style={{ textAlign: 'center', padding: 36, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14 }}>
        <MimoMascot mood="teaching" size={96} />
        <h1 className="page-title">Mimo 1-on-1 Classroom</h1>
        <p className="muted" style={{ maxWidth: 460 }}>
          Choose any chapter in <strong>Explore</strong> (or resume a saved lesson from <strong>Home</strong>) to start an interactive 1-on-1 lesson with slides and voice narration.
        </p>
        <button type="button" className="btn btn-primary" onClick={() => onNavigate('explore')}>
          Browse Chapters
        </button>
      </div>
    )
  }

  const totalSlides = Math.max(slides.length || session.total_steps, 1)
  const slideIndex = Math.min(session.current_slide_index ?? session.current_step_index ?? 0, totalSlides - 1)
  const currentSlide = slides[slideIndex] || null
  const completedSlides = session.completed_slides || []

  const playNarration = (textOverride?: string) => {
    const text = textOverride ?? currentSlide?.narration_text ?? ''
    if (!text) return
    setTtsError(null)
    setTtsState('playing')
    ttsEngine.speak(text, {
      language: activeLang,
      rate: speechRate,
      voiceURI: selectedVoice || null,
      onSentenceStart: (idx) => setActiveSentence(idx),
      onEnd: () => {
        setTtsState('idle')
        setActiveSentence(null)
      },
      onError: (msg) => {
        setTtsError(msg)
        setTtsState('idle')
        setActiveSentence(null)
      },
    })
  }

  const togglePauseNarration = () => {
    if (ttsState === 'playing') {
      ttsEngine.pause()
      setTtsState('paused')
    } else if (ttsState === 'paused') {
      ttsEngine.resume()
      setTtsState('playing')
    } else {
      playNarration()
    }
  }

  const stopNarration = () => {
    ttsEngine.stop()
    setTtsState('idle')
    setActiveSentence(null)
  }

  const goToSlide = async (nextIdx: number, markCurrentComplete = false) => {
    stopNarration()
    setHintText(null)
    setSaving(true)
    try {
      const bundle = await mimoApi.advanceSlide({
        session_id: session.id,
        slide_index: nextIdx,
        mark_completed_slide_id: markCurrentComplete && currentSlide ? currentSlide.id : undefined,
      })
      onSessionUpdated(bundle.session)
    } finally {
      setSaving(false)
    }
  }

  const handleCompleteLesson = async () => {
    stopNarration()
    setSaving(true)
    try {
      if (currentSlide) {
        await mimoApi.advanceSlide({
          session_id: session.id,
          slide_index: slideIndex,
          mark_completed_slide_id: currentSlide.id,
        })
      }
      const done = await mimoApi.completeClassroomLesson(session.id)
      onSessionUpdated(done.session)
    } finally {
      setSaving(false)
    }
  }

  const handleSubmitSlideAnswer = async (answer: string) => {
    if (!currentSlide) return
    setSaving(true)
    try {
      const res = await mimoApi.submitSlideAnswer(session.id, currentSlide.id, answer)
      setAttempts((prev) => ({
        ...prev,
        [currentSlide.id]: {
          id: Date.now(),
          slide_id: currentSlide.id,
          student_answer: answer,
          is_correct: res.is_correct ? 1 : 0,
          feedback: res.feedback,
          hints_used: prev[currentSlide.id]?.hints_used || 0,
        },
      }))
      onSessionUpdated({ ...session, completed_slides: res.completed_slides })
    } finally {
      setSaving(false)
    }
  }

  const handleHint = async () => {
    if (!currentSlide) return
    const res = await mimoApi.requestSlideHint(session.id, currentSlide.id)
    setHintText(res.hint)
  }

  const loadLiveWhiteboard = async (customRequest?: string, forceRefresh = false, langOverride?: string) => {
    if (!customRequest && !forceRefresh && currentSlide?.stored_visual?.visual) {
      setVisualError(null)
      setLiveVisual(currentSlide.stored_visual.visual)
      return
    }
    setVisualLoading(true)
    setVisualError(null)
    if (customRequest && savedSlideIndex === null) {
      setSavedSlideIndex(slideIndex)
    }
    try {
      const res = await mimoApi.generateClassroomVisuals({
        session_id: session.id,
        slide_id: currentSlide?.id,
        topic: currentSlide?.title || session.chapter,
        objective: lesson?.objectives?.[0] || `Understand ${session.chapter}`,
        explanation: currentSlide?.narration_text || currentSlide?.content?.summary || '',
        language: langOverride || (activeLang === 'hi' ? 'hi' : 'en'),
        custom_request: customRequest || '',
        force_refresh: Boolean(customRequest && forceRefresh),
      })
      setLiveVisual(res.visual)
    } catch (err) {
      setVisualError(err instanceof Error ? err.message : 'Could not generate AI whiteboard right now.')
    } finally {
      setVisualLoading(false)
    }
  }

  const handleInterruptAsk = async (e: React.FormEvent) => {
    e.preventDefault()
    const q = question.trim()
    if (!q || asking) return
    // Pause planned narration when student interrupts
    if (ttsState === 'playing') {
      ttsEngine.pause()
      setTtsState('paused')
    }
    const lower = q.toLowerCase()
    const wantsVisualBoard =
      lower.includes('explain this again') ||
      lower.includes('show me a diagram') ||
      lower.includes('give another example') ||
      lower.includes('explain in hindi') ||
      lower.includes("don't understand") ||
      lower.includes('3d') ||
      lower.includes('whiteboard') ||
      lower.includes('diagram') ||
      lower.includes('hindi mein') ||
      lower.includes('samjhao')

    setAsking(true)
    try {
      const res = await mimoApi.askMimo({
        question: q,
        session_id: session.id,
        preferred_language: activeLang,
        grade: session.grade,
        subject: session.subject,
        book: session.book,
        chapter: session.chapter,
        concept_title: currentSlide?.title,
      })
      const nextLang = res.preferred_language || activeLang
      if (res.preferred_language && res.preferred_language !== activeLang) {
        setActiveLang(res.preferred_language)
        loadOrGenerateSlides(session.id)
      }
      setQaLog((prev) => [...prev, { q, a: res.reply }])
      setQuestion('')
      if (wantsVisualBoard) {
        await loadLiveWhiteboard(q, true, nextLang === 'hi' ? 'hi' : 'en')
      }
    } finally {
      setAsking(false)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Sticky Classroom Header */}
      <div className="classroom-sticky-header" style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 14 }}>
        <div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 6 }}>
            <span className="badge badge-purple">{session.grade}</span>
            <span className="badge badge-blue">{session.subject}</span>
            {lesson && (
              <span className="badge badge-mint">
                <Clock size={12} /> ~{lesson.estimated_minutes} min
              </span>
            )}
            <span className="badge badge-yellow">Language: {activeLang}</span>
          </div>
          <h1 className="page-title" style={{ fontSize: '1.3rem' }}>
            {lesson?.title || session.chapter}
          </h1>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <div style={{ display: 'inline-flex', background: 'var(--bg)', padding: 4, borderRadius: 12, gap: 4 }}>
            <button
              type="button"
              className={`btn ${classroomView === 'journey' ? 'btn-primary' : 'btn-ghost'}`}
              style={{ minHeight: 34, padding: '4px 12px', fontSize: '0.82rem' }}
              onClick={() => setClassroomView('journey')}
            >
              Chapter Journey
            </button>
            <button
              type="button"
              className={`btn ${classroomView === 'slides' ? 'btn-primary' : 'btn-ghost'}`}
              style={{ minHeight: 34, padding: '4px 12px', fontSize: '0.82rem' }}
              onClick={() => setClassroomView('slides')}
            >
              Slide & Whiteboard
            </button>
          </div>
          {classroomView === 'slides' && (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => setOutlineOpen((v) => !v)}
            >
              <List size={16} />
              <span>Outline ({slides.length})</span>
            </button>
          )}
          <button
            type="button"
            className="btn btn-ghost"
            disabled={saving || slideIndex <= 0}
            onClick={() => goToSlide(slideIndex - 1)}
          >
            <ChevronLeft size={16} />
            <span>Prev</span>
          </button>
          {slideIndex + 1 < totalSlides ? (
            <button
              type="button"
              className="btn btn-primary"
              disabled={saving}
              onClick={() => goToSlide(slideIndex + 1, true)}
            >
              <span>Next Slide</span>
              <ChevronRight size={17} />
            </button>
          ) : (
            <button
              type="button"
              className="btn btn-primary"
              disabled={saving || session.status === 'completed'}
              onClick={handleCompleteLesson}
            >
              <CheckCircle2 size={17} />
              <span>Finish Lesson</span>
            </button>
          )}
        </div>
      </div>

      {/* Progress & Collapsible Outline */}
      <div className="card" style={{ padding: '12px 18px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.84rem', fontWeight: 800, marginBottom: 8 }}>
          <span>Slide {slideIndex + 1} of {totalSlides} · {session.status}</span>
          <span>{session.progress_percent}%</span>
        </div>
        <div className="progress-track">
          <div className="progress-fill" style={{ width: `${session.progress_percent}%` }} />
        </div>

        {outlineOpen && slides.length > 0 && (
          <div style={{ marginTop: 12, display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {slides.map((s, idx) => {
              const isDone = completedSlides.includes(s.id)
              const isCur = idx === slideIndex
              return (
                <button
                  key={s.id}
                  type="button"
                  className={`btn ${isCur ? 'btn-primary' : isDone ? 'btn-secondary' : 'btn-ghost'}`}
                  style={{ minHeight: 34, padding: '4px 10px', fontSize: '0.78rem' }}
                  onClick={() => goToSlide(idx)}
                >
                  {idx + 1}. {s.title}
                </button>
              )
            })}
          </div>
        )}
      </div>

      {/* Main Classroom Grid */}
      <div className="classroom-grid">
        <section className="whiteboard">
          {classroomView === 'journey' ? (
            <ChapterJourneyPlayer
              sessionId={session.id}
              chapterTitle={session.chapter}
              language={activeLang}
              voiceURI={selectedVoice}
              speechRate={speechRate}
              onCompleted={() => {
                onSessionUpdated({ ...session, status: 'completed' })
              }}
            />
          ) : (
            <>
              {/* Teacher & Voice Narration Controls */}
              <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 12,
              paddingBottom: 14,
              borderBottom: '1px solid var(--border)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <MimoMascot
                mood={session.status === 'completed' ? 'celebrating' : ttsState === 'playing' ? 'explaining' : 'teaching'}
                size={56}
              />
              <div>
                <div style={{ fontWeight: 900, fontSize: '0.96rem' }}>Mimo · Personal AI Teacher</div>
                <div className="muted" style={{ fontSize: '0.78rem' }}>
                  {lesson?.topics?.join(' · ') || session.book}
                </div>
              </div>
            </div>

            {currentSlide?.narration_text && (
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6 }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ minHeight: 36, padding: '4px 12px', fontSize: '0.82rem' }}
                  disabled={visualLoading}
                  onClick={() => loadLiveWhiteboard()}
                  title="Open animated AI whiteboard and 3D diagram"
                >
                  <Sparkles size={15} />
                  <span>{visualLoading ? 'Drawing Board...' : liveVisual ? 'Refresh Whiteboard' : 'Play AI Whiteboard & 3D'}</span>
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ minHeight: 36, padding: '4px 12px', fontSize: '0.82rem' }}
                  onClick={togglePauseNarration}
                >
                  {ttsState === 'playing' ? <Pause size={15} /> : <Play size={15} />}
                  <span>{ttsState === 'playing' ? 'Pause' : ttsState === 'paused' ? 'Resume' : 'Narrate'}</span>
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  style={{ minHeight: 36, padding: '4px 10px', fontSize: '0.82rem' }}
                  onClick={() => playNarration()}
                  title="Replay slide narration"
                >
                  <RotateCcw size={14} />
                </button>
                {ttsState !== 'idle' && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    style={{ minHeight: 36, padding: '4px 10px', fontSize: '0.82rem' }}
                    onClick={stopNarration}
                    title="Stop narration"
                  >
                    <Square size={14} />
                  </button>
                )}
                <select
                  aria-label="Narration speed"
                  className="select"
                  style={{ width: 'auto', minHeight: 36, padding: '4px 8px', fontSize: '0.8rem' }}
                  value={speechRate}
                  onChange={(e) => setSpeechRate(Number(e.target.value))}
                >
                  <option value={0.85}>0.85x</option>
                  <option value={1}>1.0x</option>
                  <option value={1.15}>1.15x</option>
                </select>
                {voices.length > 0 && (
                  <select
                    aria-label="Narration voice"
                    className="select"
                    style={{ width: 'auto', maxWidth: 160, minHeight: 36, padding: '4px 8px', fontSize: '0.8rem' }}
                    value={selectedVoice}
                    onChange={(e) => setSelectedVoice(e.target.value)}
                  >
                    <option value="">Auto ({activeLang})</option>
                    {voices.map((v) => (
                      <option key={v.voiceURI} value={v.voiceURI}>
                        {v.name}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            )}
          </div>

          {ttsError && (
            <div className="badge badge-yellow" style={{ borderRadius: 12, padding: '8px 12px' }}>
              <Volume2 size={14} /> {ttsError}
            </div>
          )}

          {generatingLesson && (
            <div className="card" style={{ background: 'var(--surface-sub)' }}>
              Planning topics, teaching slides, and interactive questions with Mimo...
            </div>
          )}

          {visualError && (
            <div className="badge badge-yellow" style={{ borderRadius: 12, padding: '8px 12px' }}>
              {visualError}
            </div>
          )}

          {liveVisual && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                <span className="badge badge-purple">
                  Interactive AI Whiteboard & 3D
                </span>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ minHeight: 32, padding: '4px 12px', fontSize: '0.78rem' }}
                  onClick={() => {
                    ttsEngine.stop()
                    setLiveVisual(null)
                    if (savedSlideIndex !== null) {
                      goToSlide(savedSlideIndex)
                      setSavedSlideIndex(null)
                    }
                  }}
                >
                  {savedSlideIndex !== null ? `Return to Lesson (Slide ${savedSlideIndex + 1})` : 'Back to Slide View'}
                </button>
              </div>
              <WhiteboardRenderer
                visual={liveVisual}
                language={activeLang === 'hi' ? 'hi' : 'en'}
                narrationRate={speechRate}
                voiceURI={selectedVoice || undefined}
                submittingAnswer={saving}
                onAnswerUnderstandingQuestion={
                  currentSlide ? (ans) => handleSubmitSlideAnswer(ans) : undefined
                }
              />
            </div>
          )}

          {currentSlide ? (
            <SlideRenderer
              slide={currentSlide}
              subject={session.subject}
              attempt={attempts[currentSlide.id]}
              activeSentenceIndex={activeSentence}
              submitting={saving}
              onSubmitAnswer={handleSubmitSlideAnswer}
              onRequestHint={handleHint}
              hintText={hintText}
            />
          ) : !generatingLesson ? (
            <div style={{ padding: 18, borderRadius: 14, background: 'var(--surface-warn)', border: '1px solid rgba(245, 158, 11, 0.35)', display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 900, color: '#FDE68A' }}>
                <Lock size={18} />
                <span>
                  {llmStatus?.configured === false
                    ? 'AI Teaching Engine Awaiting Provider Configuration'
                    : 'AI Teaching Engine Temporarily Unavailable'}
                </span>
              </div>
              <p className="muted">
                {providerNotice || llmStatus?.error || 'Could not generate the interactive lesson right now.'}
              </p>
              <button
                type="button"
                className="btn btn-secondary"
                style={{ alignSelf: 'flex-start' }}
                onClick={() => loadOrGenerateSlides(session.id)}
              >
                Retry Interactive Lesson
              </button>
            </div>
          ) : null}
            </>
          )}

          {session.status === 'completed' && (
            <div style={{ padding: 14, borderRadius: 14, background: 'var(--mint)', color: '#176B45', fontWeight: 800 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <CheckCircle2 size={20} />
                <span>Lesson complete! Streak and progress updated in My Learning.</span>
              </div>
            </div>
          )}

          {resources.length > 0 && (
            <div style={{ marginTop: 6 }}>
              <div style={{ fontWeight: 800, fontSize: '0.92rem', marginBottom: 4 }}>
                Official PW Library Resources ({resources.length})
              </div>
              <p className="muted" style={{ fontSize: '0.8rem', marginBottom: 10 }}>
                External PW links open in the official library using your authorized account.
              </p>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                {resources.map((res) => (
                  <a
                    key={res.id}
                    href={res.raw_value || '#'}
                    target="_blank"
                    rel="noreferrer"
                    className="card card-interactive"
                    style={{
                      padding: '8px 12px',
                      display: 'flex',
                      alignItems: 'center',
                      gap: 10,
                      textDecoration: 'none',
                      color: 'var(--text)',
                      borderRadius: 14,
                    }}
                  >
                    <ResourceIcon type={res.resource_type} size={32} />
                    <div>
                      <div style={{ fontWeight: 800, fontSize: '0.84rem' }}>{res.label}</div>
                      <div className="muted" style={{ fontSize: '0.72rem' }}>{res.platform} · External</div>
                    </div>
                  </a>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Ask Mimo During Lesson */}
        <aside className="card">
          <div className="section-title">
            <span>Ask Mimo During Lesson</span>
            <button
              type="button"
              className="btn btn-ghost"
              style={{ minHeight: 32, padding: '4px 10px', fontSize: '0.78rem' }}
              onClick={() => setDrawerOpen((v) => !v)}
            >
              <MessageSquare size={14} />
              <span>{drawerOpen ? 'Hide' : 'Toggle'}</span>
            </button>
          </div>

          <div style={{ display: drawerOpen || window.innerWidth >= 1024 ? 'flex' : 'none', flexDirection: 'column', gap: 12 }}>
            {llmStatus && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                <div className={`badge ${llmStatus.available ? 'badge-mint' : 'badge-yellow'}`}>
                  <Sparkles size={12} />
                  <span>{llmStatus.available ? `Model: ${llmStatus.primary_model}` : 'Tutoring offline'}</span>
                </div>
                <div className="badge badge-purple">Language: {activeLang}</div>
              </div>
            )}

            <div style={{ maxHeight: 320, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 10 }}>
              {qaLog.length === 0 ? (
                <p className="muted">
                  Ask Mimo a question anytime (or say &quot;in Hindi&quot; / &quot;in English&quot;). Your lesson stays paused until you resume.
                </p>
              ) : (
                qaLog.map((item, i) => (
                  <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <div className="bubble bubble-student" style={{ maxWidth: '95%' }}>{item.q}</div>
                    <div className="bubble bubble-mimo" style={{ maxWidth: '95%' }}>{item.a}</div>
                  </div>
                ))
              )}
            </div>

            <form onSubmit={handleInterruptAsk} style={{ display: 'flex', gap: 8 }}>
              <input
                type="text"
                className="input"
                placeholder="Ask a question..."
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
              />
              <button type="submit" className="btn btn-primary" disabled={asking || !question.trim()}>
                <Send size={16} />
              </button>
            </form>
          </div>
        </aside>
      </div>
    </div>
  )
}
