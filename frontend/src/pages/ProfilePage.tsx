import { useEffect, useState } from 'react'
import { Activity, Check, LogIn, LogOut, Play, RefreshCw, Save, UserPlus, Volume2 } from 'lucide-react'
import { mimoApi } from '../api/client'
import { isHindiVoice, ttsEngine, voiceMatchesLanguage, type TtsVoiceInfo } from '../tts/ttsEngine'
import type { GradeInfo, LLMStatus, StudentProfile, VoiceStatus } from '../types/mimo'

interface ProfilePageProps {
  profile: StudentProfile | null
  onProfileSaved: (profile: StudentProfile) => void
}

export function ProfilePage({ profile, onProfileSaved }: ProfilePageProps) {
  const [grades, setGrades] = useState<GradeInfo[]>([])
  const [name, setName] = useState(profile?.name || 'Learner')
  const [grade, setGrade] = useState(profile?.grade || 'Grade 5')
  const [dailyGoal, setDailyGoal] = useState(profile?.daily_goal_minutes ?? 20)
  const [voiceEnabled, setVoiceEnabled] = useState((profile?.voice_enabled ?? 1) === 1)
  const [voiceSpeed, setVoiceSpeed] = useState(profile?.voice_speed ?? 1.0)
  const [theme, setTheme] = useState(profile?.theme || 'lavender')
  const [notifications, setNotifications] = useState((profile?.notifications_enabled ?? 1) === 1)
  const [preferredLanguage, setPreferredLanguage] = useState(profile?.preferred_language || 'English (India)')
  const [preferredVoiceId, setPreferredVoiceId] = useState(profile?.preferred_voice_id || '')
  const [saving, setSaving] = useState(false)
  const [savedMsg, setSavedMsg] = useState<string | null>(null)
  const [llmStatus, setLlmStatus] = useState<LLMStatus | null>(null)
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus | null>(null)
  const [browserVoices, setBrowserVoices] = useState<TtsVoiceInfo[]>([])
  const [testingVoice, setTestingVoice] = useState(false)
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null)

  const [authEmail, setAuthEmail] = useState<string | null>(null)
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login')
  const [emailInput, setEmailInput] = useState('')
  const [passwordInput, setPasswordInput] = useState('')
  const [authError, setAuthError] = useState<string | null>(null)
  const [authBusy, setAuthBusy] = useState(false)

  const refreshDiagnostics = () => {
    mimoApi.getLlmStatus().then(setLlmStatus).catch(() => {})
    mimoApi.getVoiceStatus().then(setVoiceStatus).catch(() => {})
    mimoApi.getAuthMe().then((me) => setAuthEmail(me.authenticated ? me.email : null)).catch(() => {})
  }

  useEffect(() => {
    mimoApi
      .getGrades()
      .then((res) => setGrades(res.grades))
      .catch(() => {})
    refreshDiagnostics()
    const unsub = ttsEngine.subscribeVoices((all) => setBrowserVoices(all))
    return unsub
  }, [])

  useEffect(() => {
    if (!profile) return
    setName(profile.name)
    setGrade(profile.grade)
    setDailyGoal(profile.daily_goal_minutes)
    setVoiceEnabled(profile.voice_enabled === 1)
    setVoiceSpeed(profile.voice_speed)
    setTheme(profile.theme)
    setNotifications(profile.notifications_enabled === 1)
    setPreferredLanguage(profile.preferred_language || 'English (India)')
    setPreferredVoiceId(profile.preferred_voice_id || '')
  }, [profile])

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setAuthError(null)
    setAuthBusy(true)
    try {
      const res =
        authMode === 'register'
          ? await mimoApi.register({
              email: emailInput.trim(),
              password: passwordInput,
              name: name.trim() || 'Learner',
              grade,
              preferred_language: preferredLanguage,
            })
          : await mimoApi.login({ email: emailInput.trim(), password: passwordInput })
      setAuthEmail(res.user.email)
      setPasswordInput('')
      onProfileSaved(res.profile)
    } catch (err: any) {
      setAuthError(err.message || 'Authentication failed')
    } finally {
      setAuthBusy(false)
    }
  }

  const handleLogout = async () => {
    await mimoApi.logout().catch(() => {})
    setAuthEmail(null)
    window.location.reload()
  }

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setSavedMsg(null)
    try {
      const res = await mimoApi.updateProfile({
        name: name.trim() || 'Learner',
        grade,
        daily_goal_minutes: Number(dailyGoal) || 20,
        voice_enabled: voiceEnabled ? 1 : 0,
        voice_speed: Number(voiceSpeed) || 1.0,
        theme,
        notifications_enabled: notifications ? 1 : 0,
        preferred_language: preferredLanguage,
        preferred_voice_id: preferredVoiceId,
      })
      onProfileSaved(res.profile)
      document.documentElement.setAttribute('data-theme', res.profile.theme)
      setSavedMsg('Preferences saved to database!')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 740 }}>
      <div>
        <h1 className="page-title">Profile & Settings</h1>
        <p className="muted">Personalize your grade, learning pace, voice, and theme</p>
      </div>

      <form className="card" onSubmit={handleSave} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div>
          <label style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>Student Name</label>
          <input
            type="text"
            className="input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Your name"
          />
        </div>

        <div>
          <label style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>Class / Grade</label>
          <select className="select" value={grade} onChange={(e) => setGrade(e.target.value)}>
            {grades.map((g) => (
              <option key={g.id} value={g.name}>
                {g.name}
              </option>
            ))}
          </select>
        </div>

        <div className="grid-2">
          <div>
            <label style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>
              Daily Learning Goal (minutes)
            </label>
            <input
              type="number"
              min={5}
              max={120}
              className="input"
              value={dailyGoal}
              onChange={(e) => setDailyGoal(Number(e.target.value))}
            />
          </div>

          <div>
            <label style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>Theme</label>
            <select className="select" value={theme} onChange={(e) => setTheme(e.target.value)}>
              <option value="lavender">Violet (Default)</option>
              <option value="calm">Calm (softer, less saturated)</option>
            </select>
          </div>
        </div>

        <div className="grid-2">
          <label style={{ display: 'flex', alignItems: 'center', gap: 10, fontWeight: 700, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={voiceEnabled}
              onChange={(e) => setVoiceEnabled(e.target.checked)}
            />
            <span>Enable voice input & read-aloud</span>
          </label>

          <div>
            <label style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>
              Voice Speed ({voiceSpeed}x)
            </label>
            <select
              className="select"
              value={voiceSpeed}
              onChange={(e) => setVoiceSpeed(Number(e.target.value))}
            >
              <option value={0.85}>0.85x (Slower)</option>
              <option value={1}>1.0x (Normal)</option>
              <option value={1.15}>1.15x (Faster)</option>
            </select>
          </div>
        </div>

        <div className="grid-2">
          <div>
            <label style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>Preferred Language</label>
            <select
              className="select"
              value={preferredLanguage}
              onChange={(e) => {
                setPreferredLanguage(e.target.value)
                setPreferredVoiceId('')
              }}
            >
              <option value="English (India)">English (India)</option>
              <option value="Hindi">Hindi (हिन्दी)</option>
              <option value="Hinglish">Hinglish (Code-Switch)</option>
              {voiceStatus &&
                Object.entries(voiceStatus.languages)
                  .filter(([, meta]) => meta.tier === 'expandable')
                  .map(([langName]) => (
                    <option key={langName} value={langName}>
                      {langName} (Cloud Voice)
                    </option>
                  ))}
            </select>
          </div>

          <div>
            <label style={{ display: 'block', fontWeight: 800, marginBottom: 6 }}>
              Voice Selection
            </label>
            <select
              className="select"
              value={preferredVoiceId}
              onChange={(e) => setPreferredVoiceId(e.target.value)}
            >
              <option value="">Auto ({preferredLanguage})</option>
              {browserVoices
                .filter((v) => voiceMatchesLanguage(v, preferredLanguage))
                .map((v) => (
                  <option key={v.voiceURI} value={v.voiceURI}>
                    {v.name} ({v.lang})
                  </option>
                ))}
              {voiceStatus?.cloud_configured &&
                (voiceStatus.languages[preferredLanguage]?.voices || []).map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.label} (Cloud)
                  </option>
                ))}
            </select>
          </div>
        </div>

        <label style={{ display: 'flex', alignItems: 'center', gap: 10, fontWeight: 700, cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={notifications}
            onChange={(e) => setNotifications(e.target.checked)}
          />
          <span>Daily study reminders</span>
        </label>

        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 6 }}>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            <Save size={17} />
            <span>{saving ? 'Saving...' : 'Save Preferences'}</span>
          </button>
          {savedMsg && (
            <span className="badge badge-mint">
              <Check size={14} /> {savedMsg}
            </span>
          )}
        </div>
      </form>

      {/* Student Account (Multi-Student Auth) */}
      <section className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div className="section-title" style={{ marginBottom: 0 }}>
          <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <LogIn size={18} color="var(--primary)" /> Student Account
          </span>
          {authEmail && (
            <button type="button" className="btn btn-secondary" onClick={handleLogout} style={{ minHeight: 34, padding: '4px 12px', fontSize: '0.82rem' }}>
              <LogOut size={14} /> Sign Out
            </button>
          )}
        </div>
        {authEmail ? (
          <p className="muted">
            Signed in as <strong>{authEmail}</strong>. Your sessions, streaks, and progress are isolated to your account.
          </p>
        ) : (
          <form onSubmit={handleAuthSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                className={`btn ${authMode === 'login' ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => setAuthMode('login')}
                style={{ minHeight: 34, padding: '4px 12px', fontSize: '0.82rem' }}
              >
                <LogIn size={14} /> Sign In
              </button>
              <button
                type="button"
                className={`btn ${authMode === 'register' ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => setAuthMode('register')}
                style={{ minHeight: 34, padding: '4px 12px', fontSize: '0.82rem' }}
              >
                <UserPlus size={14} /> Create Account
              </button>
            </div>
            <div className="grid-2">
              <input
                type="email"
                className="input"
                placeholder="student@example.com"
                value={emailInput}
                onChange={(e) => setEmailInput(e.target.value)}
                required
              />
              <input
                type="password"
                className="input"
                placeholder="Password (min 8 chars)"
                value={passwordInput}
                onChange={(e) => setPasswordInput(e.target.value)}
                required
              />
            </div>
            {authError && <div style={{ color: 'var(--pink-ink)', fontWeight: 600, fontSize: '0.85rem' }} role="alert">{authError}</div>}
            <button type="submit" className="btn btn-primary" disabled={authBusy} style={{ alignSelf: 'flex-start' }}>
              {authBusy ? 'Please wait...' : authMode === 'register' ? 'Create Student Account' : 'Sign In'}
            </button>
          </form>
        )}
      </section>

      {/* Voice Engine Status & Test */}
      <section className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="section-title" style={{ marginBottom: 0 }}>
          <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Volume2 size={18} color="var(--primary)" /> Multilingual Voice Engine
          </span>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={testingVoice}
            style={{ minHeight: 34, padding: '4px 12px', fontSize: '0.82rem' }}
            onClick={async () => {
              setTestingVoice(true)
              setTestResult(null)
              const res = await ttsEngine.testVoice(preferredLanguage, preferredVoiceId || null, voiceSpeed)
              setTestResult({ ok: res.ok, message: res.message })
              setTestingVoice(false)
            }}
          >
            <Play size={14} /> {testingVoice ? 'Playing...' : 'Test Voice'}
          </button>
        </div>

        {(() => {
          const hindiVoices = browserVoices.filter((v) => isHindiVoice(v))
          const activeBest = ttsEngine.pickBestVoice(preferredLanguage, preferredVoiceId || null)
          const hasHindi = hindiVoices.length > 0
          return (
            <>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                <span className={`badge ${voiceStatus?.cloud_configured ? 'badge-mint' : 'badge-yellow'}`}>
                  {voiceStatus?.cloud_configured
                    ? `Cloud TTS: Configured (${voiceStatus.active_providers.join(', ')})`
                    : 'Cloud TTS: Not configured'}
                </span>
                <span className={`badge ${hasHindi ? 'badge-mint' : 'badge-yellow'}`}>
                  Browser Hindi voice: {hasHindi ? `Available (${hindiVoices.length})` : 'Not available'}
                </span>
                <span className="badge badge-purple">Language: {preferredLanguage}</span>
                <span className="badge badge-blue">
                  Selected voice: {activeBest ? `${activeBest.name} (${activeBest.lang})` : 'None detected'}
                </span>
              </div>

              {testResult && (
                <div
                  style={{
                    padding: '8px 12px',
                    borderRadius: 12,
                    fontSize: '0.84rem',
                    fontWeight: 700,
                    background: testResult.ok ? 'var(--mint)' : 'var(--pink)',
                    color: testResult.ok ? 'var(--mint-ink)' : 'var(--pink-ink)',
                  }}
                >
                  {testResult.message}
                </div>
              )}

              {!hasHindi && !voiceStatus?.cloud_configured && (
                <div
                  style={{
                    padding: '10px 12px',
                    borderRadius: 12,
                    background: 'var(--yellow)',
                    border: '1px solid rgba(245, 196, 94, 0.35)',
                    fontSize: '0.84rem',
                    color: 'var(--yellow-ink)',
                  }}
                >
                  <strong>How to enable Hindi voice on Windows 11 (free, no API key):</strong> Open Windows{' '}
                  <strong>Settings → Time &amp; language → Speech → Add voices → Hindi (India)</strong>, wait for
                  installation to finish, then refresh Chrome.
                </div>
              )}
            </>
          )
        })()}
      </section>

      {/* AI Model Diagnostics (Secret-Free) */}
      <section className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div className="section-title" style={{ marginBottom: 0 }}>
          <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Activity size={18} color="var(--primary)" /> AI Gateway & Model Diagnostics
          </span>
          <button
            type="button"
            className="btn btn-ghost"
            style={{ minHeight: 34, padding: '4px 10px', fontSize: '0.8rem' }}
            onClick={refreshDiagnostics}
          >
            <RefreshCw size={14} /> Refresh
          </button>
        </div>

        {llmStatus ? (
          <>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              <span className={`badge ${llmStatus.available ? 'badge-mint' : 'badge-yellow'}`}>
                {llmStatus.available ? 'Connected' : llmStatus.code || 'Unavailable'}
              </span>
              {llmStatus.provider && <span className="badge badge-purple">Provider: {llmStatus.provider}</span>}
              {llmStatus.primary_model && <span className="badge badge-blue">Primary: {llmStatus.primary_model}</span>}
              {llmStatus.current_model_used && (
                <span className="badge badge-mint">Active: {llmStatus.current_model_used}</span>
              )}
            </div>

            {llmStatus.fallback_models.length > 0 && (
              <div className="muted" style={{ fontSize: '0.84rem' }}>
                <strong>Fallback pool:</strong> {llmStatus.fallback_models.join(', ')}
              </div>
            )}

            {llmStatus.last_fallback_event && (
              <div style={{ padding: 10, borderRadius: 12, background: 'var(--yellow)', border: '1px solid rgba(245, 196, 94, 0.35)', color: 'var(--yellow-ink)', fontSize: '0.84rem' }}>
                <strong>Last failover:</strong> {llmStatus.last_fallback_event.from_model} →{' '}
                {llmStatus.last_fallback_event.to_model} ({llmStatus.last_fallback_event.reason})
              </div>
            )}

            {llmStatus.model_health && llmStatus.model_health.length > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {llmStatus.model_health.map((m) => (
                  <div
                    key={m.model_id}
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 8,
                      padding: '8px 12px',
                      borderRadius: 12,
                      background: 'var(--bg-elev)',
                      border: '1px solid var(--border)',
                      fontSize: '0.84rem',
                    }}
                  >
                    <div>
                      <strong>{m.model_id}</strong>{' '}
                      <span className="badge badge-purple" style={{ marginLeft: 4 }}>
                        {m.pricing_status}
                      </span>
                    </div>
                    <div className="muted" style={{ fontSize: '0.78rem' }}>
                      {m.in_cooldown ? 'Cooldown' : m.available ? 'Healthy' : 'Unavailable'} · ok:{m.success_count} · 429:{m.rate_limit_count} · err:{m.failure_count}
                      {m.last_latency_ms !== null ? ` · ${m.last_latency_ms}ms` : ''}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        ) : (
          <p className="muted">Loading model diagnostics...</p>
        )}
      </section>
    </div>
  )
}
