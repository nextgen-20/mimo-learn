import { Bookmark, CheckCircle2, Clock, Play } from 'lucide-react'
import type { LearningSummary, LessonSession, NavTab } from '../types/mimo'

interface MyLearningPageProps {
  summary: LearningSummary | null
  onResumeSession: (session: LessonSession) => void
  onNavigate: (tab: NavTab) => void
}

export function MyLearningPage({ summary, onResumeSession, onNavigate }: MyLearningPageProps) {
  const sessions = summary?.sessions || []
  const completed = sessions.filter((s) => s.status === 'completed')
  const inProgress = sessions.filter((s) => s.status !== 'completed')
  const savedQuestions = summary?.saved_questions || []

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div>
        <h1 className="page-title">My Learning</h1>
        <p className="muted">Your real saved lessons, progress, and bookmarked questions</p>
      </div>

      <div className="grid-3">
        <div className="card">
          <div className="muted">Completed Lessons</div>
          <div style={{ fontSize: '1.8rem', fontWeight: 900, color: 'var(--primary)' }}>
            {completed.length}
          </div>
        </div>
        <div className="card">
          <div className="muted">In-Progress Lessons</div>
          <div style={{ fontSize: '1.8rem', fontWeight: 900, color: 'var(--text)' }}>
            {inProgress.length}
          </div>
        </div>
        <div className="card">
          <div className="muted">Saved Questions</div>
          <div style={{ fontSize: '1.8rem', fontWeight: 900, color: 'var(--text)' }}>
            {savedQuestions.length}
          </div>
        </div>
      </div>

      <section className="card">
        <h2 className="section-title">In-Progress & Paused Lessons</h2>
        {inProgress.length === 0 ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <p className="muted">No lessons in progress yet.</p>
            <button
              type="button"
              className="btn btn-primary"
              style={{ alignSelf: 'flex-start' }}
              onClick={() => onNavigate('explore')}
            >
              Explore Chapters
            </button>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {inProgress.map((s) => (
              <div
                key={s.id}
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 12,
                  padding: 14,
                  borderRadius: 12,
                  background: 'var(--surface-sub)',
                  border: '1px solid var(--border)',
                }}
              >
                <div style={{ flex: 1, minWidth: 200 }}>
                  <div className="badge badge-purple" style={{ marginBottom: 4 }}>
                    <Clock size={12} /> {s.grade} · {s.subject}
                  </div>
                  <div style={{ fontWeight: 800 }}>{s.chapter}</div>
                  <div className="progress-track" style={{ marginTop: 8 }}>
                    <div className="progress-fill" style={{ width: `${s.progress_percent}%` }} />
                  </div>
                </div>
                <button type="button" className="btn btn-primary" onClick={() => onResumeSession(s)}>
                  <Play size={16} />
                  <span>Resume ({s.progress_percent}%)</span>
                </button>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="card">
        <h2 className="section-title">Completed Lessons</h2>
        {completed.length === 0 ? (
          <p className="muted">Complete a lesson in the Classroom to see it recorded here.</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {completed.map((s) => (
              <div
                key={s.id}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: 12,
                  borderRadius: 14,
                  background: 'var(--mint)',
                }}
              >
                <div>
                  <div style={{ fontWeight: 800 }}>{s.chapter}</div>
                  <div className="muted" style={{ fontSize: '0.82rem' }}>
                    {s.grade} · {s.subject} · {s.book}
                  </div>
                </div>
                <span className="badge badge-mint">
                  <CheckCircle2 size={14} /> 100%
                </span>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="card">
        <h2 className="section-title">Saved Questions</h2>
        {savedQuestions.length === 0 ? (
          <p className="muted">Save any helpful explanation in Ask Mimo to review it later.</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {savedQuestions.map((q) => (
              <div key={q.id} style={{ padding: 12, borderRadius: 14, border: '1px solid var(--border)' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 800, marginBottom: 4 }}>
                  <Bookmark size={14} color="var(--primary)" />
                  <span>{q.question}</span>
                </div>
                <div className="muted" style={{ fontSize: '0.86rem' }}>{q.answer_summary}</div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
