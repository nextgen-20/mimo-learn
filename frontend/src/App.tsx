import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { mimoApi } from './api/client'
import { AppShell } from './components/AppShell'
import { MimoMascot } from './components/MimoMascot'
import { HomePage } from './pages/HomePage'
import { OnboardingPage } from './pages/OnboardingPage'
import type {
  ChapterOutline,
  LearningSummary,
  LessonSession,
  NavTab,
  StudentProfile,
} from './types/mimo'

// Everything except Home is split into its own chunk so the first screen stays small.
const AskMimoPage = lazy(() => import('./pages/AskMimoPage').then((m) => ({ default: m.AskMimoPage })))
const ClassroomPage = lazy(() => import('./pages/ClassroomPage').then((m) => ({ default: m.ClassroomPage })))
const ExplorePage = lazy(() => import('./pages/ExplorePage').then((m) => ({ default: m.ExplorePage })))
const MyLearningPage = lazy(() => import('./pages/MyLearningPage').then((m) => ({ default: m.MyLearningPage })))
const ProfilePage = lazy(() => import('./pages/ProfilePage').then((m) => ({ default: m.ProfilePage })))
const RewardsPage = lazy(() => import('./pages/RewardsPage').then((m) => ({ default: m.RewardsPage })))

function PageFallback() {
  return (
    <div role="status" aria-busy="true" aria-label="Loading" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="skeleton" style={{ height: 32, width: '40%' }} />
      <div className="skeleton" style={{ height: 120 }} />
      <div className="skeleton" style={{ height: 120 }} />
    </div>
  )
}

function readUrlState() {
  const params = new URLSearchParams(window.location.search)
  const tab = (params.get('tab') as NavTab) || 'home'
  return {
    tab,
    grade: params.get('grade'),
    subject: params.get('subject'),
    book: params.get('book'),
    chapter: params.get('chapter'),
  }
}

export function App() {
  const initialUrl = readUrlState()
  const [activeTab, setActiveTab] = useState<NavTab>(initialUrl.tab)
  const [summary, setSummary] = useState<LearningSummary | null>(null)
  const [loadingInitial, setLoadingInitial] = useState(true)
  const [exploreGrade, setExploreGrade] = useState<string | null>(initialUrl.grade)
  const [exploreSubject, setExploreSubject] = useState<string | null>(initialUrl.subject)
  const [exploreBook, setExploreBook] = useState<string | null>(initialUrl.book)
  const [exploreChapter, setExploreChapter] = useState<string | null>(initialUrl.chapter)
  const [activeSession, setActiveSession] = useState<LessonSession | null>(null)
  const [activeOutline, setActiveOutline] = useState<ChapterOutline | null>(null)
  const [backendError, setBackendError] = useState<string | null>(null)

  const pushUrlState = useCallback(
    (next: {
      tab: NavTab
      grade?: string | null
      subject?: string | null
      book?: string | null
      chapter?: string | null
    }) => {
      const params = new URLSearchParams()
      if (next.tab && next.tab !== 'home') params.set('tab', next.tab)
      if (next.tab === 'explore') {
        if (next.grade) params.set('grade', next.grade)
        if (next.subject) params.set('subject', next.subject)
        if (next.book) params.set('book', next.book)
        if (next.chapter) params.set('chapter', next.chapter)
      }
      const qs = params.toString()
      const url = qs ? `${window.location.pathname}?${qs}` : window.location.pathname
      window.history.pushState({}, '', url)
    },
    []
  )

  useEffect(() => {
    const onPop = () => {
      const st = readUrlState()
      setActiveTab(st.tab)
      setExploreGrade(st.grade)
      setExploreSubject(st.subject)
      setExploreBook(st.book)
      setExploreChapter(st.chapter)
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const refreshSummary = useCallback(() => {
    mimoApi
      .getLearningSummary()
      .then((res) => {
        setSummary(res)
        setBackendError(null)
        if (res.profile?.theme) {
          document.documentElement.setAttribute('data-theme', res.profile.theme)
        }
      })
      .catch((err) => {
        setBackendError(err.message || 'Backend API unreachable')
      })
      .finally(() => setLoadingInitial(false))
  }, [])

  useEffect(() => {
    refreshSummary()
  }, [refreshSummary])

  const handleNavigate = (tab: NavTab) => {
    setActiveTab(tab)
    pushUrlState({ tab })
  }

  const handleSelectSubject = (grade: string, subject: string) => {
    setExploreGrade(grade)
    setExploreSubject(subject)
    setExploreBook(null)
    setExploreChapter(null)
    setActiveTab('explore')
    pushUrlState({ tab: 'explore', grade, subject })
  }

  const handleStartLesson = async (params: {
    grade: string
    subject: string
    book: string
    chapter: string
    chapter_number?: string
    mode?: 'lesson' | 'revision'
  }) => {
    try {
      const res = await mimoApi.startOrResumeSession(params)
      setActiveSession(res.session)
      setActiveOutline(res.outline)
      setActiveTab('classroom')
      refreshSummary()
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : 'Could not open that lesson.')
    }
  }

  const handleResumeSession = async (sess: LessonSession) => {
    try {
      const res = await mimoApi.startOrResumeSession({
        grade: sess.grade,
        subject: sess.subject,
        book: sess.book,
        chapter: sess.chapter,
        chapter_number: sess.chapter_number,
        mode: sess.mode,
      })
      setActiveSession(res.session)
      setActiveOutline(res.outline)
      setActiveTab('classroom')
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : 'Could not resume that lesson.')
    }
  }

  const handleProfileSaved = (profile: StudentProfile) => {
    setSummary((prev) => (prev ? { ...prev, profile } : prev))
    refreshSummary()
  }

  const studentName = summary?.profile.name || 'Learner'
  const studentGrade = summary?.profile.grade || 'Grade 5'

  if (loadingInitial) {
    return (
      <div role="status" style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 14, background: 'var(--bg)' }}>
        <MimoMascot mood="thinking" size={72} />
        <div className="muted">Loading Mimo…</div>
      </div>
    )
  }

  if (summary && summary.profile.onboarding_completed === 0) {
    return (
      <OnboardingPage
        initialProfile={summary.profile}
        onComplete={(profile) => {
          handleProfileSaved(profile)
          setActiveTab('home')
        }}
      />
    )
  }

  return (
    <AppShell
      activeTab={activeTab}
      onNavigate={handleNavigate}
      studentName={studentName}
      studentGrade={studentGrade}
      streakDays={summary?.streak_days ?? 0}
      bestStreak={summary?.best_streak ?? 0}
    >
      {backendError && (
        <div className="alert alert-error" role="alert" style={{ marginBottom: 16 }}>
          <div>
            <strong>Something went wrong.</strong> {backendError}
            <div style={{ fontSize: '0.8rem', marginTop: 4, opacity: 0.85 }}>
              If the server isn't running, start it with <code>python -m mimo_curriculum.server</code>.
            </div>
          </div>
        </div>
      )}

      <Suspense fallback={<PageFallback />}>
      {activeTab === 'home' && (
        <HomePage
          summary={summary}
          onNavigate={handleNavigate}
          onSelectSubject={handleSelectSubject}
          onStartLesson={handleStartLesson}
          onResumeSession={handleResumeSession}
        />
      )}

      {activeTab === 'explore' && (
        <ExplorePage
          initialGrade={exploreGrade || studentGrade}
          initialSubject={exploreSubject}
          initialBook={exploreBook}
          initialChapter={exploreChapter}
          onRouteChange={(r) => {
            setExploreGrade(r.grade)
            setExploreSubject(r.subject)
            setExploreBook(r.book)
            setExploreChapter(r.chapter)
            pushUrlState({ tab: 'explore', ...r })
          }}
          onStartLesson={handleStartLesson}
        />
      )}

      {activeTab === 'ask' && <AskMimoPage studentGrade={studentGrade} />}

      {activeTab === 'classroom' && (
        <ClassroomPage
          session={activeSession}
          outline={activeOutline}
          onSessionUpdated={(s) => {
            setActiveSession(s)
            refreshSummary()
          }}
          onNavigate={handleNavigate}
          onStartLesson={handleStartLesson}
        />
      )}

      {activeTab === 'learning' && (
        <MyLearningPage
          summary={summary}
          onResumeSession={handleResumeSession}
          onNavigate={handleNavigate}
        />
      )}

      {activeTab === 'rewards' && <RewardsPage summary={summary} />}

      {activeTab === 'profile' && (
        <ProfilePage profile={summary?.profile || null} onProfileSaved={handleProfileSaved} />
      )}
      </Suspense>
    </AppShell>
  )
}

export default App
