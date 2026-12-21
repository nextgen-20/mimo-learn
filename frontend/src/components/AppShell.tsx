import type { ReactNode } from 'react'
import {
  Award,
  BookOpen,
  Compass,
  Flame,
  GraduationCap,
  Home,
  MessageCircle,
  Sparkles,
  User,
} from 'lucide-react'
import type { NavTab } from '../types/mimo'
import { MimoLogo, MimoMascot } from './MimoMascot'

interface AppShellProps {
  activeTab: NavTab
  onNavigate: (tab: NavTab) => void
  studentName: string
  studentGrade: string
  streakDays?: number
  bestStreak?: number
  children: ReactNode
}

const DESKTOP_NAV: Array<{ id: NavTab; label: string; icon: typeof Home }> = [
  { id: 'home', label: 'Home', icon: Home },
  { id: 'explore', label: 'Explore', icon: Compass },
  { id: 'ask', label: 'Ask Mimo', icon: MessageCircle },
  { id: 'classroom', label: 'Classroom', icon: GraduationCap },
  { id: 'learning', label: 'My Learning', icon: BookOpen },
  { id: 'rewards', label: 'Rewards', icon: Award },
  { id: 'profile', label: 'Profile', icon: User },
]

export function AppShell({
  activeTab,
  onNavigate,
  studentName,
  studentGrade,
  streakDays = 0,
  bestStreak = 0,
  children,
}: AppShellProps) {
  return (
    <div className="mimo-shell">
      {/* Desktop Sidebar */}
      <aside className="mimo-sidebar" aria-label="Main navigation">
        <div className="mimo-brand">
          <MimoLogo height={36} />
          <span className="badge badge-purple">{studentGrade}</span>
        </div>

        <nav className="mimo-nav-list">
          {DESKTOP_NAV.map((item) => {
            const Icon = item.icon
            const isActive = activeTab === item.id
            return (
              <button
                key={item.id}
                type="button"
                className={`mimo-nav-btn ${isActive ? 'active' : ''}`}
                onClick={() => onNavigate(item.id)}
                aria-current={isActive ? 'page' : undefined}
              >
                <Icon size={19} aria-hidden="true" />
                <span>{item.label}</span>
              </button>
            )
          })}
        </nav>

        <div className="mimo-sidebar-foot">
          <strong>{studentName}</strong>
          <span>{studentGrade}</span>
        </div>
      </aside>

      {/* Main Column */}
      <div className="mimo-main-wrap">
        {/* Mobile Topbar */}
        <header className="mimo-mobile-topbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <MimoMascot mood="teaching" size={34} />
            <div>
              <div className="mimo-brand-title" style={{ fontSize: '1.05rem' }}>
                Mimo
              </div>
              <div className="muted" style={{ fontSize: '0.74rem' }}>
                {studentGrade}
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <button
              type="button"
              className={`streak-fire-pill ${streakDays > 0 ? 'active' : ''}`}
              onClick={() => onNavigate('rewards')}
              title={`Everyday Streak: ${streakDays} day(s) · Best: ${bestStreak}`}
              aria-label={`Everyday streak: ${streakDays} days`}
            >
              <Flame size={16} fill={streakDays > 0 ? 'currentColor' : 'none'} />
              <span>{streakDays}</span>
            </button>
            </div>
        </header>

        {/* Desktop Top-Right Everyday Streak Corner */}
        <div className="streak-corner-bar">
          <button
            type="button"
            className={`streak-fire-pill ${streakDays > 0 ? 'active' : ''}`}
            onClick={() => onNavigate('rewards')}
            title={`Best streak: ${bestStreak} day(s)`}
            aria-label={`Everyday streak: ${streakDays} days`}
          >
            <Flame size={17} fill={streakDays > 0 ? 'currentColor' : 'none'} />
            <span>{streakDays} {streakDays === 1 ? 'day' : 'days'} streak</span>
            {bestStreak > 0 && (
              <span className="streak-best-tag">Best {bestStreak}</span>
            )}
          </button>
        </div>

        <main className="mimo-content">{children}</main>

        {/* Mobile 5-Item Bottom Navigation */}
        <nav className="mimo-bottom-nav" aria-label="Mobile navigation">
          <button
            type="button"
            className={`bottom-item ${activeTab === 'home' ? 'active' : ''}`}
            onClick={() => onNavigate('home')}
          >
            <Home size={20} />
            <span>Home</span>
          </button>

          <button
            type="button"
            className={`bottom-item ${activeTab === 'explore' ? 'active' : ''}`}
            onClick={() => onNavigate('explore')}
          >
            <Compass size={20} />
            <span>Explore</span>
          </button>

          <div style={{ textAlign: 'center' }}>
            <button
              type="button"
              className="bottom-center-mimo"
              onClick={() => onNavigate('ask')}
              aria-label="Ask Mimo"
            >
              <Sparkles size={24} />
            </button>
            <span
              style={{
                display: 'block',
                fontSize: '0.7rem',
                fontWeight: 650,
                color: activeTab === 'ask' ? 'var(--secondary)' : 'var(--text-muted)',
                marginTop: 2,
              }}
            >
              Mimo
            </span>
          </div>

          <button
            type="button"
            className={`bottom-item ${activeTab === 'learning' ? 'active' : ''}`}
            onClick={() => onNavigate('learning')}
          >
            <BookOpen size={20} />
            <span>Learning</span>
          </button>

          <button
            type="button"
            className={`bottom-item ${activeTab === 'profile' ? 'active' : ''}`}
            onClick={() => onNavigate('profile')}
          >
            <User size={20} />
            <span>Profile</span>
          </button>
        </nav>
      </div>
    </div>
  )
}
