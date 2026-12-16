import { useEffect, useState } from 'react'
import { BookOpen, ChevronRight, Flame, Play, Sparkles, Target, Trophy } from 'lucide-react'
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

export function HomePage({ summary, onNavigate, onSelectSubject, onStartLesson, onResumeSession }: HomePageProps) {
  const grade = summary?.profile.grade || 'Grade 5'
  const studentName = summary?.profile.name || 'Learner'
  const [subjects, setSubjects] = useState<SubjectWithBooks[]>([])
  const [pathChapters, setPathChapters] = useState<ChapterItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    mimoApi.getSubjects(grade).then(async (res) => {
      if (!active) return
      setSubjects(res.subjects)
      if (res.subjects.length) {
        const chapters = await mimoApi.getChapters(grade, res.subjects[0].subject)
        if (active) setPathChapters(chapters.chapters.slice(0, 4))
      } else if (active) setPathChapters([])
    }).catch((err) => {
      if (active) setError(err.message || 'Could not load your subjects. Please try again.')
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [grade])

  const latest = summary?.latest_session || null
  const firstSubject = subjects[0]?.subject || ''
  const totalChapters = subjects.reduce((sum, subject) => sum + subject.books.reduce((n, book) => n + book.canonical_chapter_count, 0), 0)

  return (
    <div className="mimo-home">
      <section className="home-welcome">
        <div className="home-welcome-copy">
          <div className="home-eyebrow"><Sparkles size={14} /> YOUR LEARNING SPACE</div>
          <h1>Good to see you, {studentName}!</h1>
          <p>Your next big idea is just one lesson away.</p>
          <div className="home-stat-row">
            <span><Target size={15} /> {summary?.profile.daily_goal_minutes ?? 20} min goal</span>
            <span><Flame size={15} /> {summary?.streak_days ?? 0} day streak</span>
            <span><BookOpen size={15} /> {totalChapters} chapters</span>
          </div>
        </div>
        <div className="home-mascot-wrap"><MimoMascot mood="explaining" size={112} /></div>
        <div className="home-welcome-orb home-welcome-orb-one" />
        <div className="home-welcome-orb home-welcome-orb-two" />
      </section>

      {error && <div className="card home-error"><strong>Curriculum unavailable:</strong> {error}</div>}

      <section className="home-continue">
        <div className="home-continue-top">
          <div><span className="home-section-kicker">PICK UP WHERE YOU LEFT OFF</span><h2>Continue learning</h2></div>
          <span className="home-progress-bubble">{latest ? latest.progress_percent + '%' : 'NEW'}</span>
        </div>
        {latest ? (
          <div className="home-continue-content">
            <div className="home-continue-info">
              <span className="home-subject-label">{latest.subject} <span>·</span> {latest.book}</span>
              <h3>{latest.chapter}</h3>
              <div className="home-progress-track"><span style={{ width: Math.max(0, Math.min(100, latest.progress_percent)) + '%' }} /></div>
              <p>{latest.progress_percent}% complete <span>·</span> {latest.status.replace('_', ' ')}</p>
            </div>
            <button type="button" className="home-primary-button" onClick={() => onResumeSession(latest)}><Play size={17} fill="currentColor" /> Continue <ChevronRight size={17} /></button>
          </div>
        ) : (
          <div className="home-continue-content">
            <div className="home-continue-info"><span className="home-subject-label">YOUR FIRST ADVENTURE</span><h3>Start with a chapter you’re curious about.</h3><p>Short topics, helpful visuals and quick understanding checks.</p></div>
            <button type="button" className="home-primary-button" onClick={() => onNavigate('explore')}><Play size={17} fill="currentColor" /> Explore lessons <ChevronRight size={17} /></button>
          </div>
        )}
      </section>

      <section className="home-section">
        <div className="home-section-heading">
          <div><span className="home-section-kicker">EXPLORE YOUR WORLD</span><h2>My subjects</h2></div>
          <button type="button" className="home-text-button" onClick={() => onNavigate('explore')}>All subjects <ChevronRight size={16} /></button>
        </div>
        {loading ? <div className="home-loading">Preparing your learning space…</div> : (
          <div className="home-subject-grid">
            {subjects.map((subject, index) => {
              const count = subject.books.reduce((sum, book) => sum + book.canonical_chapter_count, 0)
              return (
                <button key={subject.subject} type="button" className={'home-subject-card home-subject-tone-' + (index % 4)} onClick={() => onSelectSubject(grade, subject.subject)}>
                  <span className="home-subject-icon"><SubjectIcon subject={subject.subject} size={27} /></span>
                  <span className="home-subject-copy"><strong>{subject.subject}</strong><small>{subject.books.length} {subject.books.length === 1 ? 'book' : 'books'} · {count} chapters</small></span>
                  <span className="home-subject-arrow"><ChevronRight size={18} /></span>
                </button>
              )
            })}
            {subjects.length === 0 && <div className="home-loading">No subjects are available for {grade} yet.</div>}
          </div>
        )}
      </section>

      <div className="home-lower-grid">
        <section className="home-path-panel">
          <div className="home-section-heading"><div><span className="home-section-kicker">ONE STEP AT A TIME</span><h2>Your learning path</h2></div><span className="home-grade-chip">{grade}</span></div>
          {pathChapters.length ? (
            <div className="home-chapter-list">
              {pathChapters.map((chapter, index) => (
                <div className="home-chapter-row" key={chapter.canonical_chapter_id}>
                  <span className={'home-chapter-number ' + (chapter.session_status === 'completed' ? 'is-done' : '')}>{chapter.session_status === 'completed' ? '✓' : index + 1}</span>
                  <div className="home-chapter-copy"><strong>{chapter.chapter_name}</strong><small>{chapter.book} · {chapter.progress_percent}% complete</small></div>
                  <button type="button" aria-label={'Start ' + chapter.chapter_name} onClick={() => onStartLesson({ grade, subject: firstSubject, book: chapter.book, chapter: chapter.chapter_name, chapter_number: chapter.chapter_number, mode: 'lesson' })}><ChevronRight size={18} /></button>
                </div>
              ))}
            </div>
          ) : <p className="home-muted">{loading ? 'Loading chapter milestones…' : 'Choose a subject to see its chapter path.'}</p>}
        </section>
        <aside className="home-side-stack">
          <section className="home-mission-card">
            <div className="home-mission-icon"><Trophy size={21} /></div><span className="home-section-kicker">YOUR DAILY MOMENTUM</span>
            <h3>Small steps add up.</h3><p>Keep your learning streak going with one focused session today.</p>
            <div className="home-mission-stats"><span><strong>{summary?.completed_count ?? 0}</strong> lessons completed</span><span><strong>{summary?.saved_questions.length ?? 0}</strong> saved questions</span></div>
            <button type="button" className="home-text-button" onClick={() => onNavigate('rewards')}>View rewards <ChevronRight size={16} /></button>
          </section>
          <section className="home-ask-card"><MimoMascot mood="thinking" size={58} /><div><strong>Curious about something?</strong><p>Ask Mimo to explain it in a simpler way.</p></div><button type="button" onClick={() => onNavigate('ask')}>Ask Mimo <ChevronRight size={16} /></button></section>
        </aside>
      </div>
    </div>
  )
}
