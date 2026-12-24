import { useEffect, useState } from 'react'
import { ArrowRight, Sparkles } from 'lucide-react'
import { mimoApi } from '../api/client'
import { MimoLogo } from '../components/MimoMascot'
import type { GradeInfo, StudentProfile } from '../types/mimo'

interface OnboardingPageProps {
  initialProfile: StudentProfile | null
  onComplete: (profile: StudentProfile) => void
}

export function OnboardingPage({ initialProfile, onComplete }: OnboardingPageProps) {
  const [grades, setGrades] = useState<GradeInfo[]>([])
  const [name, setName] = useState(
    initialProfile?.name && initialProfile.name !== 'Learner' ? initialProfile.name : ''
  )
  const [grade, setGrade] = useState(initialProfile?.grade || 'Grade 5')
  const [preferredLanguage, setPreferredLanguage] = useState(
    initialProfile?.preferred_language || 'English (India)'
  )
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    mimoApi
      .getGrades()
      .then((res) => setGrades(res.grades))
      .catch((err) => setError(err.message || 'Could not load grades'))
  }, [])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const cleanName = name.trim()
    if (!cleanName) {
      setError('Please enter your name so Mimo knows what to call you.')
      return
    }
    setSaving(true)
    setError(null)
    try {
      const res = await mimoApi.updateProfile({
        name: cleanName,
        grade,
        preferred_language: preferredLanguage,
        onboarding_completed: 1,
      })
      onComplete(res.profile)
    } catch (err: any) {
      setError(err.message || 'Could not save your profile')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      style={{
        minHeight: '100vh',
        background: 'var(--bg)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 20,
      }}
    >
      <form
        onSubmit={handleSubmit}
        className="card"
        style={{
          width: '100%',
          maxWidth: 520,
          padding: 32,
          display: 'flex',
          flexDirection: 'column',
          gap: 20,
          boxShadow: 'var(--shadow-md)',
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', textAlign: 'center', gap: 12 }}>
          <MimoLogo height={64} />
          <span className="badge badge-purple">
            <Sparkles size={14} /> Welcome to your learning companion
          </span>
          <h1 className="page-title" style={{ fontSize: '1.5rem' }}>
            Let&apos;s set up your learning space
          </h1>
          <p className="muted">
            Tell Mimo your name and class so we can show the right subjects and books for you.
          </p>
        </div>

        <div>
          <label htmlFor="onboard-name" style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>
            What&apos;s your name?
          </label>
          <input
            id="onboard-name"
            type="text"
            className="input"
            placeholder="e.g. Aarav"
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoFocus
          />
        </div>

        <div>
          <label htmlFor="onboard-grade" style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>
            Select your class / level
          </label>
          <select
            id="onboard-grade"
            className="select"
            value={grade}
            onChange={(e) => setGrade(e.target.value)}
          >
            {grades.map((g) => (
              <option key={g.id} value={g.name}>
                {g.name} ({g.subject_count} subjects)
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="onboard-language" style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>
            Preferred teaching language
          </label>
          <select
            id="onboard-language"
            className="select"
            value={preferredLanguage}
            onChange={(e) => setPreferredLanguage(e.target.value)}
          >
            <option value="English (India)">English (India)</option>
            <option value="Hindi">Hindi (हिन्दी)</option>
            <option value="Hinglish">Hinglish (Hindi + English)</option>
          </select>
        </div>

        {error && (
          <div style={{ color: 'var(--pink-ink)', fontWeight: 600, fontSize: '0.88rem' }} role="alert">{error}</div>
        )}

        <button type="submit" className="btn btn-primary" disabled={saving} style={{ width: '100%' }}>
          <span>{saving ? 'Saving...' : 'Start Learning with Mimo'}</span>
          <ArrowRight size={18} />
        </button>
      </form>
    </div>
  )
}
