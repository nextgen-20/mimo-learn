import { useEffect, useState } from 'react'
import { BookOpen, ChevronRight, Flame, Play, Target } from 'lucide-react'
import { mimoApi } from '../api/client'
import { MimoMascot } from '../components/MimoMascot'
import { SubjectIcon } from '../components/SubjectIcon'
import type { ChapterItem, LearningSummary, LessonSession, NavTab, SubjectWithBooks } from '../types/mimo'

interface HomePageProps {
  summary: LearningSummary | null
  onNavigate: (tab: NavTab) => void
  onSelectSubject: (grade: string, subject: string) => void
  onStartLesson: (params: { grade: string; subject: string; book: string; chapter: string; chapter_number?: string; mode?: 'lesson' | 'revision' }) => void
  onResumeSession: (session: LessonSession) => void
}

function greeting(): string {
  const h = new Date().getHours()
  if (h < 5) return 'Still up'
  if (h < 12) return 'Good morning'
  if (h < 17) return 'Good afternoon'
  return 'Good evening'
}

export function HomePage({ summary, onNavigate, onSelectSubject, onStartLesson, onResumeSession }: HomePageProps) {
  const grade = summary?.profile.grade || 'Grade 5'
  const studentName = summary?.profile.name || 'Learner'
  const [subjects, setSubjects] = useState<SubjectWithBooks[]>([])
  const [pathChapters, setPathChapters] = useState<ChapterItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const focusSubject = summary?.latest_session?.subject || ''

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    mimoApi
      .getSubjects(grade)
      .then(async (res) => {
        if (!active) return
        setSubjects(res.subjects)
        if (res.subjects.length) {
          const focus = res.subjects.find((s) => s.subject === focusSubject) || res.subjects[0]
          const chapters = await mimoApi.getChapters(grade, focus.subject)
          if (active) setPathChapters(chapters.chapters.slice(0, 5))
        } else if (active) setPathChapters([])
      })
      .catch((err) => {
        if (active) setError(err.message || 'Could not load your subjects. Please try again.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [grade, focusSubject])

  const latest = summary?.latest_session || null
  const resumable = latest && latest.status !== 'completed' ? latest : null
  const firstSubject = (subjects.find((s) => s.subject === focusSubject) || subjects[0])?.subject || ''
  const nextChapter = pathChapters.find((c) => c.session_status !== 'completed') || null
  const totalChapters = subjects.reduce(
    (sum, s) => sum + s.books.reduce((n, b) => n + b.canonical_chapter_count, 0),
    0
  )

  const startChapter = (chapter: ChapterItem) =>
    onStartLesson({
      grade,
      subject: firstSubject,
      book: chapter.book,
      chapter: chapter.chapter_name,
      chapter_number: chapter.chapter_number,
      mode: 'lesson',
    })

  return (
    <div className="mimo-home">
      <section className="home-hero" aria-label="Welcome">
        <div>
          <span className="eyebrow">{grade}</span>
          <h1>{greeting()}, {studentName}</h1>
          <p className="home-hero-sub">
            {resumable
              ? 'Your last lesson is saved exactly where you stopped.'
              : 'Short lessons, clear visuals and a tutor whenever you get stuck.'}
          </p>
          <div className="home-hero-meta">
            <span><Target size={14} aria-hidden="true" /> {summary?.profile.daily_goal_minutes ?? 20} min daily goal</span>
            <span><Flame size={14} aria-hidden="true" /> {summary?.streak_days ?? 0} day streak</span>
            {totalChapters > 0 && <span><BookOpen size={14} aria-hidden="true" /> {totalChapters} chapters</span>}
          </div>
        </div>
        <div className="hero-mascot"><MimoMascot mood="explaining" size={104} /></div>
      </section>

      {error && (
        <div className="alert alert-error" role="alert">
          <div><strong>Curriculum unavailable.</strong> {error}</div>
        </div>
      )}

      <section className="next-up" aria-label="Next learning action">
        {resumable ? (
          <>
            <div style={{ minWidth: 0 }}>
              <span className="eyebrow">Continue learning</span>
              <h2>{resumable.chapter}</h2>
              <p className="next-up-path">{resumable.subject} · {resumable.book}</p>
              <div className="next-up-progress">
                <div className="progress-track" role="progressbar" aria-valuenow={resumable.progress_percent} aria-valuemin={0} aria-valuemax={100} aria-label="Lesson progress">
                  <div className="progress-fill" style={{ width: `${Math.max(0, Math.min(100, resumable.progress_percent))}%` }} />
                </div>
                <span>{resumable.progress_percent}%</span>
              </div>
            </div>
            <button type="button" className="btn btn-primary" onClick={() => onResumeSession(resumable)}>
              <Play size={16} fill="currentColor" aria-hidden="true" /> Continue
            </button>
          </>
        ) : nextChapter ? (
          <>
            <div style={{ minWidth: 0 }}>
              <span className="eyebrow">Up next</span>
              <h2>{nextChapter.chapter_name}</h2>
              <p className="next-up-path">{firstSubject} · {nextChapter.book}</p>
            </div>
            <button type="button" className="btn btn-primary" onClick={() => startChapter(nextChapter)}>
              <Play size={16} fill="currentColor" aria-hidden="true" /> Start lesson
            </button>
          </>
        ) : (
          <>
            <div style={{ minWidth: 0 }}>
              <span className="eyebrow">Get started</span>
              <h2>Choose a chapter you're curious about</h2>
              <p className="next-up-path">Browse subjects and books for {grade}.</p>
            </div>
            <button type="button" className="btn btn-primary" onClick={() => onNavigate('explore')}>
              Explore lessons <ChevronRight size={16} aria-hidden="true" />
            </button>
          </>
        )}
      </section>

      <section className="home-section" aria-labelledby="home-subjects">
        <div className="home-section-heading">
          <h2 id="home-subjects">Subjects</h2>
          <button type="button" className="home-text-button" onClick={() => onNavigate('explore')}>
            Browse all <ChevronRight size={15} aria-hidden="true" />
          </button>
        </div>
        {loading ? (
          <div className="home-subject-list" aria-busy="true">
            {[0, 1, 2, 3].map((i) => <div key={i} className="skeleton" style={{ height: 66 }} />)}
          </div>
        ) : (
          <div className="home-subject-list">
            {subjects.map((subject) => {
              const count = subject.books.reduce((sum, b) => sum + b.canonical_chapter_count, 0)
              return (
                <button key={subject.subject} type="button" className="home-subject-row" onClick={() => onSelectSubject(grade, subject.subject)}>
                  <span className="home-subject-icon"><SubjectIcon subject={subject.subject} size={24} /></span>
                  <span className="home-subject-copy">
                    <strong>{subject.subject}</strong>
                    <small>{subject.books.length} {subject.books.length === 1 ? 'book' : 'books'} · {count} chapters</small>
                  </span>
                  <ChevronRight className="home-subject-arrow" size={17} aria-hidden="true" />
                </button>
              )
            })}
            {subjects.length === 0 && !error && <p className="muted">No subjects are available for {grade} yet.</p>}
          </div>
        )}
      </section>

      <div className="home-lower">
        <section className="card" aria-labelledby="home-path">
          <div className="section-title" style={{ marginBottom: 4 }}>
            <h2 id="home-path" style={{ fontSize: '1rem' }}>{firstSubject ? `${firstSubject} path` : 'Learning path'}</h2>
          </div>
          {pathChapters.length ? (
            <div>
              {pathChapters.map((chapter, index) => {
                const done = chapter.session_status === 'completed'
                return (
                  <div className="chapter-row" key={chapter.canonical_chapter_id}>
                    <span className={`chapter-row-num ${done ? 'is-done' : ''}`}>{done ? '✓' : index + 1}</span>
                    <div className="chapter-row-copy">
                      <strong>{chapter.chapter_name}</strong>
                      <small>{chapter.book} · {chapter.progress_percent}% complete</small>
                    </div>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => startChapter(chapter)} aria-label={`${done ? 'Revisit' : 'Start'} ${chapter.chapter_name}`}>
                      {done ? 'Revisit' : 'Start'}
                    </button>
                  </div>
                )
              })}
            </div>
          ) : (
            <p className="muted" style={{ paddingTop: 8 }}>{loading ? 'Loading chapters…' : 'Choose a subject to see its chapters.'}</p>
          )}
        </section>

        <aside style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <section className="card" aria-label="Progress">
            <div className="grid-2" style={{ gap: 12 }}>
              <div className="stat">
                <span className="stat-value">{summary?.completed_count ?? 0}</span>
                <span className="stat-label">lessons completed</span>
              </div>
              <div className="stat">
                <span className="stat-value">{summary?.saved_questions.length ?? 0}</span>
                <span className="stat-label">saved questions</span>
              </div>
            </div>
            <button type="button" className="home-text-button" style={{ marginTop: 12 }} onClick={() => onNavigate('learning')}>
              View my learning <ChevronRight size={15} aria-hidden="true" />
            </button>
          </section>

          <section className="tutor-prompt">
            <MimoMascot mood="thinking" size={48} />
            <div style={{ flex: 1, minWidth: 0 }}>
              <strong>Stuck on something?</strong>
              <p>Ask Mimo to explain it another way.</p>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => onNavigate('ask')}>Ask</button>
          </section>
        </aside>
      </div>
    </div>
  )
}
