import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  ListOrdered,
  MessageCircle,
  Pause,
  Play,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Volume2,
  X,
} from 'lucide-react'
import { mimoApi } from '../api/client'
import { classifyReply, explainAiFailure, failureFromError } from '../api/aiStatus'
import { ChapterJourneyPlayer } from '../components/ChapterJourneyPlayer'
import { MimoMascot } from '../components/MimoMascot'
import { ResourceIcon } from '../components/ResourceIcon'
import { RichText } from '../components/RichText'
import { SlideRenderer } from '../components/SlideRenderer'
import { splitSentences, ttsEngine, type TtsVoiceInfo } from '../tts/ttsEngine'
import type {
  ChapterItem,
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

// The AI whiteboard (and, inside it, three.js) is only fetched when a student opens it.
const WhiteboardRenderer = lazy(() =>
  import('../components/WhiteboardRenderer').then((m) => ({ default: m.WhiteboardRenderer }))
)

interface ClassroomPageProps {
  session: LessonSession | null
  outline: ChapterOutline | null
  onSessionUpdated: (sess: LessonSession) => void
  onNavigate: (tab: NavTab) => void
  onStartLesson?: (params: {
    grade: string
    subject: string
    book: string
    chapter: string
    chapter_number?: string
    mode?: 'lesson' | 'revision'
  }) => Promise<void> | void
}

interface QaItem {
  q: string
  a: string
}

const isDesktop = () => typeof window !== 'undefined' && window.matchMedia('(min-width: 1024px)').matches

export function ClassroomPage({ session, outline, onSessionUpdated, onNavigate, onStartLesson }: ClassroomPageProps) {
  const [railOpen, setRailOpen] = useState<boolean>(isDesktop)
  const [tutorOpen, setTutorOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const [qaLog, setQaLog] = useState<QaItem[]>([])
  const [asking, setAsking] = useState(false)
  const [askError, setAskError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [resources, setResources] = useState<ResourceItem[]>([])
  const [llmStatus, setLlmStatus] = useState<LLMStatus | null>(null)
  const [siblings, setSiblings] = useState<ChapterItem[]>([])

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
  // Mimo 2.0 Chapter Journey is the default experience; the slide player is the alternative view.
  const [view, setView] = useState<'journey' | 'slides'>('journey')

  const [ttsState, setTtsState] = useState<'idle' | 'playing' | 'paused'>('idle')
  const [activeSentence, setActiveSentence] = useState<number | null>(null)
  const [ttsError, setTtsError] = useState<string | null>(null)
  const [voices, setVoices] = useState<TtsVoiceInfo[]>([])
  const [selectedVoice, setSelectedVoice] = useState<string>('')
  const [speechRate, setSpeechRate] = useState<number>(1.0)
  const [showVoiceOptions, setShowVoiceOptions] = useState(false)

  const stageRef = useRef<HTMLDivElement>(null)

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

  // The player owns the whole viewport while a lesson is open.
  useEffect(() => {
    if (!session) return
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = prev
    }
  }, [session])

  const loadOrGenerateSlides = useCallback(
    (sessionId: number) => {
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
          setProviderNotice(err.message || 'The AI teaching engine is currently unavailable.')
        })
        .finally(() => setGeneratingLesson(false))
    },
    [onSessionUpdated]
  )

  useEffect(() => {
    if (!session) {
      setResources([])
      setLesson(null)
      setSlides([])
      setSiblings([])
      return
    }
    setLiveVisual(null)
    setSavedSlideIndex(null)
    setActionError(null)

    mimoApi
      .getChapterDetail(session.grade, session.subject, session.book, session.chapter, session.chapter_number)
      .then((res) => setResources(res.resources))
      .catch(() => setResources([]))

    mimoApi
      .getChapters(session.grade, session.subject, session.book)
      .then((res) => setSiblings(res.chapters))
      .catch(() => setSiblings([]))

    if (view !== 'slides') return
    mimoApi
      .getSlideClassroom(session.id)
      .then((bundle) => {
        setLesson(bundle.lesson)
        setSlides(bundle.slides)
        setAttempts(bundle.attempts)
        if (!bundle.lesson || bundle.slides.length === 0) loadOrGenerateSlides(session.id)
      })
      .catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.id, view])

  const totalSlides = Math.max(slides.length || session?.total_steps || 1, 1)
  const slideIndex = session
    ? Math.min(session.current_slide_index ?? session.current_step_index ?? 0, totalSlides - 1)
    : 0
  const currentSlide = slides[slideIndex] || null
  const completedSlides = session?.completed_slides || []

  const sentences = useMemo(() => splitSentences(currentSlide?.narration_text || ''), [currentSlide?.narration_text])

  const chapterPos = useMemo(() => {
    if (!session) return { prev: null as ChapterItem | null, next: null as ChapterItem | null }
    const i = siblings.findIndex((c) => c.chapter_name === session.chapter)
    if (i < 0) return { prev: null, next: null }
    return { prev: siblings[i - 1] || null, next: siblings[i + 1] || null }
  }, [siblings, session])

  const stopNarration = useCallback(() => {
    ttsEngine.stop()
    setTtsState('idle')
    setActiveSentence(null)
  }, [])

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

  const goToSlide = useCallback(
    async (nextIdx: number, markCurrentComplete = false) => {
      if (!session) return
      stopNarration()
      setHintText(null)
      setActionError(null)
      setSaving(true)
      try {
        const bundle = await mimoApi.advanceSlide({
          session_id: session.id,
          slide_index: nextIdx,
          mark_completed_slide_id: markCurrentComplete && currentSlide ? currentSlide.id : undefined,
        })
        onSessionUpdated(bundle.session)
        stageRef.current?.scrollTo({ top: 0 })
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'Could not change slide. Your progress was not saved.')
      } finally {
        setSaving(false)
      }
    },
    [session, currentSlide, onSessionUpdated, stopNarration]
  )

  const handleCompleteLesson = async () => {
    if (!session) return
    stopNarration()
    setActionError(null)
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
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not finish the lesson. Please try again.')
    } finally {
      setSaving(false)
    }
  }

  const handleSubmitSlideAnswer = async (answer: string) => {
    if (!session || !currentSlide) return
    setSaving(true)
    setActionError(null)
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
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not check your answer. Please try again.')
    } finally {
      setSaving(false)
    }
  }

  const handleHint = async () => {
    if (!session || !currentSlide) return
    try {
      const res = await mimoApi.requestSlideHint(session.id, currentSlide.id)
      setHintText(res.hint)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not load a hint right now.')
    }
  }

  const loadLiveWhiteboard = async (customRequest?: string, forceRefresh = false, langOverride?: string) => {
    if (!session) return
    if (!customRequest && !forceRefresh && currentSlide?.stored_visual?.visual) {
      setVisualError(null)
      setLiveVisual(currentSlide.stored_visual.visual)
      return
    }
    setVisualLoading(true)
    setVisualError(null)
    if (customRequest && savedSlideIndex === null) setSavedSlideIndex(slideIndex)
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
      setVisualError(err instanceof Error ? err.message : 'Could not generate the visual right now.')
    } finally {
      setVisualLoading(false)
    }
  }

  const handleInterruptAsk = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!session) return
    const q = question.trim()
    if (!q || asking) return
    if (ttsState === 'playing') {
      ttsEngine.pause()
      setTtsState('paused')
    }
    const lower = q.toLowerCase()
    const wantsVisualBoard = [
      'explain this again', 'show me a diagram', 'give another example', 'explain in hindi',
      "don't understand", '3d', 'whiteboard', 'diagram', 'hindi mein', 'samjhao',
    ].some((k) => lower.includes(k))

    setAsking(true)
    setAskError(null)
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
      if (classifyReply(res.response_kind) === 'unavailable') {
        // The server returned an error sentence, not an answer: show it as a failure, keep the question.
        const f = explainAiFailure(res.response_kind)
        setAskError(`${f.title}. ${f.detail}`)
        return
      }
      setQaLog((prev) => [...prev, { q, a: res.reply }])
      setQuestion('')
      if (wantsVisualBoard) await loadLiveWhiteboard(q, true, nextLang === 'hi' ? 'hi' : 'en')
    } catch (err) {
      // Never invent an answer: show the real failure and keep the question so it can be re-sent.
      const f = failureFromError(err)
      setAskError(`${f.title}. ${f.detail}`)
    } finally {
      setAsking(false)
    }
  }

  // Keyboard: ← / → change slide, Esc closes the tutor. Ignored while typing.
  const keyHandler = useRef<(e: KeyboardEvent) => void>(() => {})
  keyHandler.current = (e) => {
    const t = e.target as HTMLElement | null
    if (t && ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName)) return
    if (e.key === 'Escape' && tutorOpen) setTutorOpen(false)
    if (view !== 'slides' || saving || e.metaKey || e.ctrlKey || e.altKey) return
    if (e.key === 'ArrowRight' && slideIndex + 1 < totalSlides) goToSlide(slideIndex + 1, true)
    if (e.key === 'ArrowLeft' && slideIndex > 0) goToSlide(slideIndex - 1)
  }
  useEffect(() => {
    if (!session) return
    const fn = (e: KeyboardEvent) => keyHandler.current(e)
    window.addEventListener('keydown', fn)
    return () => window.removeEventListener('keydown', fn)
  }, [session])

  if (!session || !outline) {
    return (
      <div className="card state-card">
        <MimoMascot mood="teaching" size={88} />
        <h1 className="page-title">Classroom</h1>
        <p className="muted" style={{ maxWidth: 420 }}>
          Choose a chapter in Explore, or resume a saved lesson from Home, to open it here with slides, narration and quick checks.
        </p>
        <button type="button" className="btn btn-primary" onClick={() => onNavigate('explore')}>Browse chapters</button>
      </div>
    )
  }

  const isLast = slideIndex + 1 >= totalSlides
  const caption = ttsState !== 'idle' && activeSentence !== null ? sentences[activeSentence] : null
  const finished = session.status === 'completed'
  const slidesView = view === 'slides'

  const startSibling = (c: ChapterItem) =>
    onStartLesson?.({
      grade: session.grade,
      subject: session.subject,
      book: c.book || session.book,
      chapter: c.chapter_name,
      chapter_number: c.chapter_number,
      mode: 'lesson',
    })

  return (
    <div className={`player ${railOpen && slidesView ? '' : 'rail-closed'} ${tutorOpen ? 'tutor-open' : ''}`} role="region" aria-label={`Lesson: ${lesson?.title || session.chapter}`}>
      {/* Top bar */}
      <header className="player-top" style={{ position: 'relative' }}>
        <button type="button" className="btn btn-ghost btn-sm btn-icon" onClick={() => { stopNarration(); onNavigate('learning') }} aria-label="Leave lesson">
          <ArrowLeft size={17} aria-hidden="true" />
        </button>
        {slidesView && (
          <button type="button" className="btn btn-ghost btn-sm btn-icon" onClick={() => setRailOpen((v) => !v)} aria-expanded={railOpen} aria-label="Toggle lesson outline">
            <ListOrdered size={17} aria-hidden="true" />
          </button>
        )}
        <div className="player-title">
          <div className="player-crumb">{session.grade} · {session.subject} · {session.book}</div>
          <h1>{(slidesView && lesson?.title) || session.chapter}</h1>
        </div>
        <div className="view-toggle" role="group" aria-label="Lesson view">
          <button type="button" aria-pressed={!slidesView} onClick={() => { stopNarration(); setView('journey') }}>Journey</button>
          <button type="button" aria-pressed={slidesView} onClick={() => { stopNarration(); setView('slides') }}>Slides</button>
        </div>
        {slidesView && lesson && (
          <span className="badge badge-mint" style={{ whiteSpace: 'nowrap' }}>
            <Clock size={12} aria-hidden="true" /> ~{lesson.estimated_minutes} min
          </span>
        )}
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => setTutorOpen(true)}>
          <MessageCircle size={15} aria-hidden="true" /> <span>Ask Mimo</span>
        </button>
        {slidesView && <div
          className="player-segments"
          style={{ position: 'absolute', left: 0, right: 0, bottom: 0, margin: 0 }}
          role="progressbar"
          aria-label="Lesson progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={session.progress_percent}
        >
          {Array.from({ length: totalSlides }).map((_, i) => {
            const id = slides[i]?.id
            const done = id !== undefined && completedSlides.includes(id)
            return <span key={i} className={`player-seg ${i === slideIndex ? 'current' : done ? 'done' : ''}`} />
          })}
        </div>}
      </header>

      {/* Chapter / slide rail */}
      <nav className="player-rail" aria-label="Lesson outline">
        <div className="rail-heading">
          <strong>{session.chapter}</strong>
          <span>{completedSlides.length} of {totalSlides} slides done</span>
        </div>
        {slides.map((s, idx) => {
          const done = completedSlides.includes(s.id)
          const cur = idx === slideIndex
          return (
            <button
              key={s.id}
              type="button"
              className={`rail-item ${cur ? 'current' : ''} ${done ? 'done' : ''}`}
              aria-current={cur ? 'step' : undefined}
              disabled={saving}
              onClick={() => goToSlide(idx)}
            >
              <span className="rail-dot" aria-hidden="true">{done ? <Check size={11} /> : idx + 1}</span>
              <span>{s.title}</span>
            </button>
          )
        })}
        {slides.length === 0 && <p className="muted" style={{ padding: '0 8px' }}>Slides appear here once the lesson is ready.</p>}

        {(chapterPos.prev || chapterPos.next) && onStartLesson && (
          <div style={{ marginTop: 16, paddingTop: 12, borderTop: '1px solid var(--border)', display: 'flex', flexDirection: 'column', gap: 6 }}>
            {chapterPos.prev && (
              <button type="button" className="rail-item" onClick={() => startSibling(chapterPos.prev!)}>
                <ChevronLeft size={16} aria-hidden="true" />
                <span><small>Previous chapter</small>{chapterPos.prev.chapter_name}</span>
              </button>
            )}
            {chapterPos.next && (
              <button type="button" className="rail-item" onClick={() => startSibling(chapterPos.next!)}>
                <ChevronRight size={16} aria-hidden="true" />
                <span><small>Next chapter</small>{chapterPos.next.chapter_name}</span>
              </button>
            )}
          </div>
        )}
      </nav>

      {/* Stage */}
      <main className="player-stage" ref={stageRef} id="lesson-stage" tabIndex={-1}>
        <div className="stage-inner">
          {!slidesView && (
            <ChapterJourneyPlayer
              sessionId={session.id}
              chapterTitle={session.chapter}
              language={activeLang}
              voiceURI={selectedVoice}
              speechRate={speechRate}
              onCompleted={() => onSessionUpdated({ ...session, status: 'completed' })}
            />
          )}
          {slidesView && (
            <>
          {actionError && (
            <div className="alert alert-error" role="alert"><AlertCircle size={16} aria-hidden="true" /><span>{actionError}</span></div>
          )}
          {ttsError && (
            <div className="alert alert-warn" role="status"><Volume2 size={16} aria-hidden="true" /><span>{ttsError}</span></div>
          )}

          {generatingLesson && (
            <div className="card" role="status" aria-live="polite" style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
              <MimoMascot mood="thinking" size={44} />
              <div>
                <strong>Mimo is preparing your lesson</strong>
                <p className="muted">Planning slides and quick checks for this chapter. This can take a few seconds.</p>
              </div>
            </div>
          )}

          {visualError && (
            <div className="alert alert-warn" role="alert"><AlertCircle size={16} aria-hidden="true" /><span>{visualError}</span></div>
          )}

          {liveVisual && (
            <div className="board">
              <div className="board-kicker">
                <span className="board-tag is-visual">Interactive whiteboard</span>
                <button
                  type="button"
                  className="board-btn"
                  onClick={() => {
                    ttsEngine.stop()
                    setLiveVisual(null)
                    if (savedSlideIndex !== null) {
                      goToSlide(savedSlideIndex)
                      setSavedSlideIndex(null)
                    }
                  }}
                >
                  {savedSlideIndex !== null ? `Return to slide ${savedSlideIndex + 1}` : 'Back to slides'}
                </button>
              </div>
              <Suspense fallback={<div role="status" style={{ padding: 28, textAlign: 'center', color: 'var(--ink-muted)' }}>Loading whiteboard…</div>}>
                <WhiteboardRenderer
                  visual={liveVisual}
                  language={activeLang === 'hi' ? 'hi' : 'en'}
                  narrationRate={speechRate}
                  voiceURI={selectedVoice || undefined}
                  submittingAnswer={saving}
                  onAnswerUnderstandingQuestion={currentSlide ? (ans) => handleSubmitSlideAnswer(ans) : undefined}
                />
              </Suspense>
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
            <div className="card state-card" style={{ margin: '4vh auto' }}>
              <AlertCircle size={28} color="var(--yellow-ink)" aria-hidden="true" />
              <h2 style={{ fontSize: '1.1rem' }}>
                {llmStatus?.configured === false ? 'The AI tutor isn’t configured yet' : 'This lesson couldn’t be prepared'}
              </h2>
              <p className="muted">
                {providerNotice || llmStatus?.error || 'The teaching engine did not return a lesson. Nothing has been made up in its place.'}
              </p>
              <button type="button" className="btn btn-primary" onClick={() => loadOrGenerateSlides(session.id)}>
                <RotateCcw size={15} aria-hidden="true" /> Try again
              </button>
            </div>
          ) : null}

          {finished && (
            <div className="lesson-complete" role="status">
              <CheckCircle2 size={24} aria-hidden="true" />
              <div style={{ flex: 1 }}>
                <strong>Lesson complete</strong>
                <p style={{ fontSize: '0.88rem', opacity: 0.9 }}>Your progress and streak are saved in My Learning.</p>
              </div>
              {chapterPos.next && onStartLesson ? (
                <button type="button" className="btn btn-primary btn-sm" onClick={() => startSibling(chapterPos.next!)}>
                  Next chapter <ChevronRight size={15} aria-hidden="true" />
                </button>
              ) : (
                <button type="button" className="btn btn-primary btn-sm" onClick={() => onNavigate('learning')}>My Learning</button>
              )}
            </div>
          )}

          {resources.length > 0 && (
            <section aria-label="Library resources">
              <h2 style={{ fontSize: '0.92rem', fontWeight: 700, marginBottom: 8 }}>Library resources ({resources.length})</h2>
              <div className="resources-strip">
                {resources.map((res) => (
                  <a key={res.id} href={res.raw_value || '#'} target="_blank" rel="noreferrer" className="resource-link">
                    <ResourceIcon type={res.resource_type} size={28} />
                    <span>
                      <strong style={{ display: 'block', fontWeight: 650 }}>{res.label}</strong>
                      <span style={{ color: 'var(--text-muted)', fontSize: '0.74rem' }}>{res.platform} · opens externally</span>
                    </span>
                  </a>
                ))}
              </div>
            </section>
          )}
            </>
          )}
        </div>
      </main>

      {/* Dock: captions + transport */}
      {slidesView && (
      <footer className="player-dock">
        {currentSlide?.narration_text && (
          <div className={`caption-bar ${caption ? '' : 'idle'}`} aria-live="off">
            {caption || (ttsState === 'paused' ? 'Paused' : 'Press play to hear this slide. Captions follow the narration.')}
          </div>
        )}

        <div className="dock-row">
          <div className="dock-group">
            <button type="button" className="btn btn-ghost btn-sm" disabled={saving || slideIndex <= 0} onClick={() => goToSlide(slideIndex - 1)}>
              <ChevronLeft size={16} aria-hidden="true" /> Back
            </button>
          </div>

          <div className="dock-group">
            {currentSlide?.narration_text && (
              <>
                <button type="button" className="btn btn-secondary btn-sm" onClick={togglePauseNarration} aria-label={ttsState === 'playing' ? 'Pause narration' : ttsState === 'paused' ? 'Resume narration' : 'Play narration'}>
                  {ttsState === 'playing' ? <Pause size={15} aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}
                  <span>{ttsState === 'playing' ? 'Pause' : ttsState === 'paused' ? 'Resume' : 'Narrate'}</span>
                </button>
                <button type="button" className="btn btn-ghost btn-sm btn-icon" onClick={() => playNarration()} aria-label="Replay narration">
                  <RotateCcw size={14} aria-hidden="true" />
                </button>
                {ttsState !== 'idle' && (
                  <button type="button" className="btn btn-ghost btn-sm btn-icon" onClick={stopNarration} aria-label="Stop narration">
                    <Square size={13} aria-hidden="true" />
                  </button>
                )}
                <button type="button" className="btn btn-ghost btn-sm" aria-expanded={showVoiceOptions} onClick={() => setShowVoiceOptions((v) => !v)}>
                  <Volume2 size={14} aria-hidden="true" /> {speechRate}x
                </button>
                <button type="button" className="btn btn-ghost btn-sm" disabled={visualLoading} onClick={() => loadLiveWhiteboard()} title="Open an animated whiteboard and 3D view of this slide">
                  <Sparkles size={14} aria-hidden="true" /> {visualLoading ? 'Drawing…' : liveVisual ? 'Redraw' : 'Visualise'}
                </button>
              </>
            )}
          </div>

          <div className="dock-group">
            <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', fontVariantNumeric: 'tabular-nums' }}>
              {slideIndex + 1} / {totalSlides}
            </span>
            {!isLast ? (
              <button type="button" className="btn btn-primary btn-sm" disabled={saving || !currentSlide} onClick={() => goToSlide(slideIndex + 1, true)}>
                Next <ChevronRight size={16} aria-hidden="true" />
              </button>
            ) : (
              <button type="button" className="btn btn-primary btn-sm" disabled={saving || finished || !currentSlide} onClick={handleCompleteLesson}>
                <CheckCircle2 size={16} aria-hidden="true" /> Finish lesson
              </button>
            )}
          </div>
        </div>

        {showVoiceOptions && (
          <div className="dock-row" style={{ justifyContent: 'center' }}>
            <label className="muted" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              Speed
              <select className="select" style={{ width: 'auto', minHeight: 34 }} value={speechRate} onChange={(e) => setSpeechRate(Number(e.target.value))}>
                <option value={0.85}>0.85x</option>
                <option value={1}>1.0x</option>
                <option value={1.15}>1.15x</option>
              </select>
            </label>
            {voices.length > 0 && (
              <label className="muted" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                Voice
                <select className="select" style={{ width: 'auto', maxWidth: 200, minHeight: 34 }} value={selectedVoice} onChange={(e) => setSelectedVoice(e.target.value)}>
                  <option value="">Auto ({activeLang})</option>
                  {voices.map((v) => <option key={v.voiceURI} value={v.voiceURI}>{v.name}</option>)}
                </select>
              </label>
            )}
          </div>
        )}
      </footer>
      )}

      {/* Tutor drawer: the lesson stays visible and where it was */}
      {tutorOpen && (
        <aside className="player-drawer" role="dialog" aria-label="Ask Mimo about this lesson">
          <div className="drawer-head">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
              <MimoMascot mood={asking ? 'thinking' : 'teaching'} size={34} />
              <div style={{ minWidth: 0 }}>
                <strong style={{ display: 'block', fontSize: '0.92rem' }}>Ask Mimo</strong>
                <span className="muted" style={{ fontSize: '0.74rem' }}>
                  {currentSlide ? `About: ${currentSlide.title}` : session.chapter}
                </span>
              </div>
            </div>
            <button type="button" className="btn btn-ghost btn-sm btn-icon" onClick={() => setTutorOpen(false)} aria-label="Close tutor">
              <X size={16} aria-hidden="true" />
            </button>
          </div>

          <div className="drawer-body">
            {llmStatus && !llmStatus.available && (
              <div className="alert alert-warn" role="status">
                <AlertCircle size={16} aria-hidden="true" />
                <span>{llmStatus.configured ? 'The tutor is temporarily unavailable.' : 'The tutor isn’t configured on this server.'} Your lesson still works.</span>
              </div>
            )}
            {qaLog.length === 0 && !asking && (
              <p className="muted">
                Ask anything about this slide, or say “explain in Hindi” or “show me a diagram”. The lesson pauses where it is and waits for you.
              </p>
            )}
            {qaLog.map((item, i) => (
              <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <div className="msg msg-user"><div className="msg-body">{item.q}</div></div>
                <div className="msg msg-mimo"><div className="msg-body"><RichText text={item.a} /></div></div>
              </div>
            ))}
            {asking && (
              <div className="msg msg-mimo" role="status" aria-label="Mimo is thinking"><div className="typing"><i /><i /><i /></div></div>
            )}
            {askError && <div className="alert alert-error" role="alert"><AlertCircle size={16} aria-hidden="true" /><span>{askError}</span></div>}
          </div>

          <form className="drawer-foot" onSubmit={handleInterruptAsk} style={{ display: 'flex', gap: 8 }}>
            <label className="sr-only" htmlFor="lesson-question">Your question</label>
            <input
              id="lesson-question"
              type="text"
              className="input"
              placeholder="Ask a question…"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              autoFocus
            />
            <button type="submit" className="btn btn-primary btn-icon" disabled={asking || !question.trim()} aria-label="Send question">
              <Send size={16} aria-hidden="true" />
            </button>
          </form>
        </aside>
      )}
    </div>
  )
}
