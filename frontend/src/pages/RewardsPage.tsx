import { Award, CheckCircle2, Flame, Sparkles, Star } from 'lucide-react'
import type { LearningSummary } from '../types/mimo'

interface RewardsPageProps {
  summary: LearningSummary | null
}

export function RewardsPage({ summary }: RewardsPageProps) {
  const completed = summary?.completed_count ?? 0
  const streak = summary?.streak_days ?? 0
  const inProgress = summary?.in_progress_count ?? 0
  const savedCount = summary?.saved_questions.length ?? 0

  const badges = [
    {
      title: 'First Step',
      desc: 'Start your first 1-on-1 lesson with Mimo',
      earned: completed + inProgress >= 1,
      tint: 'var(--yellow)',
    },
    {
      title: 'Chapter Finisher',
      desc: 'Complete 1 full chapter lesson',
      earned: completed >= 1,
      tint: 'var(--mint)',
    },
    {
      title: 'Curious Mind',
      desc: 'Save a question in Ask Mimo',
      earned: savedCount >= 1,
      tint: 'var(--blue)',
    },
    {
      title: 'Steady Learner',
      desc: 'Learn across 3 different days',
      earned: streak >= 3,
      tint: 'var(--pink)',
    },
  ]

  const earnedCount = badges.filter((b) => b.earned).length

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="card welcome-card">
        <div>
          <span className="badge badge-purple" style={{ marginBottom: 8 }}>
            <Sparkles size={14} /> Positive Milestones
          </span>
          <h1 className="page-title">Your Learning Journey</h1>
          <p className="muted">
            Badges and milestones reflect your real saved progress—no invented points.
          </p>
        </div>
      </div>

      <div className="grid-3">
        <div className="card">
          <div className="muted">Current Streak (Best: {summary?.best_streak ?? 0})</div>
          <div style={{ fontSize: '1.8rem', fontWeight: 900, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Flame size={24} color="#ffb36b" /> {streak} {streak === 1 ? 'day' : 'days'}
          </div>
        </div>
        <div className="card">
          <div className="muted">Chapters Completed</div>
          <div style={{ fontSize: '1.8rem', fontWeight: 900, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Star size={24} color="var(--primary)" /> {completed}
          </div>
        </div>
        <div className="card">
          <div className="muted">Badges Earned</div>
          <div style={{ fontSize: '1.8rem', fontWeight: 900, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Award size={24} color="var(--mint-ink)" /> {earnedCount} / {badges.length}
          </div>
        </div>
      </div>

      <section>
        <h2 className="section-title">Achievement Badges</h2>
        <div className="grid-2">
          {badges.map((b) => (
            <div
              key={b.title}
              className="card"
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 14,
                opacity: b.earned ? 1 : 0.65,
              }}
            >
              <div
                style={{
                  width: 52,
                  height: 52,
                  borderRadius: 16,
                  background: b.tint,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}
              >
                {b.earned ? <CheckCircle2 size={24} color="var(--mint-ink)" /> : <Award size={24} color="var(--text-muted)" />}
              </div>
              <div>
                <div style={{ fontWeight: 900 }}>{b.title}</div>
                <div className="muted" style={{ fontSize: '0.84rem' }}>{b.desc}</div>
                <span className={`badge ${b.earned ? 'badge-mint' : 'badge-purple'}`} style={{ marginTop: 6 }}>
                  {b.earned ? 'Earned' : 'In progress'}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
