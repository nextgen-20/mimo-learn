import { useEffect, useState } from 'react'
import { Flame, Play, Target } from 'lucide-react'
import { mimoApi } from '../api/client'
import { MimoMascot } from '../components/MimoMascot'
import { SubjectIcon } from '../components/SubjectIcon'
import type {
  ChapterItem,
  LearningSummary,
  LessonSession,
  NavTab,
  SubjectWithBooks,
} from '../types/mimo'

interface HomePageProps {
  summary: LearningSummary | null
  onNavigate: (tab: NavTab) => void
  onSelectSubject: (grade: string, subject: string) => void
  onStartLesson: (params: {
    grade: string
    subject: string
    book: string
    chapter: string
    chapter_number?: string
    mode?: 'lesson' | 'revision'
  }) => void
  onResumeSession: (session: LessonSession) => void
}

export function HomePage({
  summary,
  onNavigate,
  onSelectSubject,
  onStartLesson,
  onResumeSession,
}: HomePageProps) {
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
    mimoApi
      .getSubjects(grade)
      .then(async (res) => {
        if (!active) return
        setSubjects(res.subjects)
        if (res.subjects.length > 0) {
          const firstSubj = res.subjects[0].subject
          const chRes = await mimoApi.getChapters(grade, firstSubj)
          if (active) setPathChapters(chRes.chapters.slice(0, 5))
        } else {
          setPathChapters([])
        }
      })
      .catch((err) => {
        if (active) setError(err.message || 'Could not load curriculum for your grade')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [grade])

  const latest = summary?.latest_session || null
  const firstSubject = subjects[0]?.subject
  const recommendedChapter = pathChapters[0] || null

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      {/* A. Welcome Section */}
      <section className="card welcome-card">
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            <span className="badge badge-purple">{grade}</span>
            <span className="badge badge-mint">
              <Target size={14} /> {summary?.profile.daily_goal_minutes ?? 20} min goal
            </span>
            <span className="badge badge-yellow" title={`Best streak: ${summary?.best_streak ?? 0} days`}>
              <Flame size={14} /> {summary?.streak_days ?? 0} day streak
            </span>
          </div>
          <h1 className="page-title">Hey {studentName}, ready to learn?</h1>
          <p className="muted" style={{ maxWidth: 520 }}>
            Pick up right where you left off or explore a subject below.
          </p>
        </div>
      </section>

      {error && (
        <div className="card" style={{ borderColor: 'rgba(244, 63, 94, 0.45)', background: 'var(--surface-error)' }}>
          <strong>Could not load curriculum:</strong> {error}
        </div>
      )}

      <div className="home-layout">
        <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
          {/* B. Primary Action — Continue Learning */}
          <section className="card" style={{ borderColor: 'var(--border-glow)', background: 'var(--surface)' }}>
            <div className="section-title">
              <span>Continue Learning</span>
            </div>
            {latest ? (
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 14,
                  background: 'var(--surface-sub)',
                  padding: 16,
                  borderRadius: 12,
                  border: '1px solid var(--border)',
                }}
              >
                <div style={{ flex: 1, minWidth: 220 }}>
                  <div className="badge badge-purple" style={{ marginBottom: 6 }}>
                    {latest.subject} · {latest.book}
                  </div>
                  <div style={{ fontWeight: 800, fontSize: '1.05rem', marginBottom: 8 }}>
                    {latest.chapter}
                  </div>
                  <div className="progress-track">
                    <div className="progress-fill" style={{ width: `${latest.progress_percent}%` }} />
                  </div>
                  <div className="muted" style={{ fontSize: '0.8rem', marginTop: 6 }}>
                    {latest.progress_percent}% complete · {latest.status.replace('_', ' ')}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => onResumeSession(latest)}
                >
                  <Play size={16} />
                  <span>Continue Learning</span>
                </button>
              </div>
            ) : (
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
                <p className="muted" style={{ maxWidth: 420 }}>
                  Start your first 1-on-1 lesson in {grade} to save your progress and build a daily streak.
                </p>
                <button type="button" className="btn btn-primary" onClick={() => onNavigate('explore')}>
                  <Play size={16} />
                  <span>Start First Lesson</span>
                </button>
              </div>
            )}
          </section>

          {/* C. My Subjects */}
          <section>
            <div className="section-title">
              <span>My Subjects ({subjects.length})</span>
            </div>
            {loading ? (
              <div className="card muted">Loading {grade} subjects...</div>
            ) : (
              <div className="subject-grid">
                {subjects.map((subj) => {
                  const totalChapters = subj.books.reduce(
                    (acc, b) => acc + b.canonical_chapter_count,
                    0
                  )
                  return (
                    <button
                      key={subj.subject}
                      type="button"
                      className="card card-interactive subject-tile"
                      onClick={() => onSelectSubject(grade, subj.subject)}
                    >
                      <SubjectIcon subject={subj.subject} size={20} />
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontWeight: 800, fontSize: '0.92rem', color: 'var(--text)', lineHeight: 1.25 }}>
                          {subj.subject}
                        </div>
                        <div className="muted" style={{ fontSize: '0.76rem' }}>
                          {subj.books.length} {subj.books.length === 1 ? 'book' : 'books'} · {totalChapters} ch.
                        </div>
                      </div>
                    </button>
                  )
                })}
              </div>
            )}
          </section>

          {/* D. Learning Paths */}
          <section className="card">
            <div className="section-title">
              <span>Learning Path · {firstSubject || grade}</span>
              <span className="badge badge-blue">Grade-specific</span>
            </div>
            {pathChapters.length === 0 ? (
              <div className="muted">Select a subject to view chapter milestones.</div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {pathChapters.map((ch, idx) => (
                  <div
                    key={ch.canonical_chapter_id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 12,
                      padding: '10px 12px',
                      borderRadius: 12,
                      background: 'var(--surface-sub)',
                      border: '1px solid var(--border)',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
                      <span className="badge badge-purple">#{ch.chapter_number || idx + 1}</span>
                      <div style={{ minWidth: 0 }}>
                        <div
                          style={{
                            fontWeight: 800,
                            fontSize: '0.94rem',
                            whiteSpace: 'nowrap',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                          }}
                        >
                          {ch.chapter_name}
                        </div>
                        <div className="muted" style={{ fontSize: '0.78rem' }}>
                          {ch.book} · {ch.progress_percent}%
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      style={{ minHeight: 36, padding: '6px 12px', fontSize: '0.82rem' }}
                      onClick={() =>
                        onStartLesson({
                          grade,
                          subject: firstSubject || '',
                          book: ch.book,
                          chapter: ch.chapter_name,
                          chapter_number: ch.chapter_number,
                          mode: 'lesson',
                        })
                      }
                    >
                      Start
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>

        {/* Right Contextual Panel */}
        <aside style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          {/* E. Daily Mission */}
          <div className="card" style={{ background: 'var(--surface-warn)', borderColor: 'rgba(245, 158, 11, 0.35)' }}>
            <div className="section-title" style={{ marginBottom: 8 }}>
              <span>Daily Mission</span>
              <span className="badge badge-yellow">Today</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, fontSize: '0.88rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>Completed lessons</span>
                <strong>{summary?.completed_count ?? 0}</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>In-progress sessions</span>
                <strong>{summary?.in_progress_count ?? 0}</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>Saved questions</span>
                <strong>{summary?.saved_questions.length ?? 0}</strong>
              </div>
            </div>
          </div>

          {/* F. Mimo Recommendation */}
          <div className="card" style={{ background: '#F4F8FF', borderColor: '#D6E4FF' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
              <MimoMascot mood="explaining" size={50} />
              <div>
                <div style={{ fontWeight: 800, fontSize: '0.96rem' }}>Mimo Recommends</div>
                <div className="muted" style={{ fontSize: '0.78rem' }}>
                  Based on your {latest ? 'learning history' : `${grade} catalogue`}
                </div>
              </div>
            </div>
            {latest ? (
              <>
                <p className="muted" style={{ marginBottom: 12 }}>
                  Resume <strong>{latest.chapter}</strong> in {latest.subject} ({latest.progress_percent}% done).
                </p>
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ width: '100%' }}
                  onClick={() => onResumeSession(latest)}
                >
                  Resume Lesson
                </button>
              </>
            ) : recommendedChapter && firstSubject ? (
              <>
                <p className="muted" style={{ marginBottom: 12 }}>
                  Start with <strong>{recommendedChapter.chapter_name}</strong> ({firstSubject}).
                </p>
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ width: '100%' }}
                  onClick={() =>
                    onStartLesson({
                      grade,
                      subject: firstSubject,
                      book: recommendedChapter.book,
                      chapter: recommendedChapter.chapter_name,
                      chapter_number: recommendedChapter.chapter_number,
                      mode: 'lesson',
                    })
                  }
                >
                  Start Chapter
                </button>
              </>
            ) : (
              <p className="muted">Browse Explore to choose a chapter.</p>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
