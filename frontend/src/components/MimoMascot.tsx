import type { MascotMood } from '../types/mimo'

interface MimoMascotProps {
  mood?: MascotMood
  size?: number
  className?: string
  showMoodLabel?: boolean
}

const MOOD_STYLES: Record<MascotMood, { ring: string; label: string; bg: string; fg: string }> = {
  teaching: { ring: '#7956E8', label: 'Teaching', bg: '#EDE8FF', fg: '#5B35D5' },
  listening: { ring: '#2563EB', label: 'Listening', bg: '#E2EEFF', fg: '#1D4ED8' },
  thinking: { ring: '#D97706', label: 'Thinking', bg: '#FFF0B8', fg: '#92400E' },
  encouraging: { ring: '#DB2777', label: 'You got this!', bg: '#FFE2ED', fg: '#9D174D' },
  celebrating: { ring: '#16A34A', label: 'Great job!', bg: '#DDF6E9', fg: '#166534' },
  explaining: { ring: '#0D9488', label: 'Let us try another way', bg: '#CCFBF1', fg: '#0F766E' },
}

export function MimoMascot({ mood = 'teaching', size = 84, className = '', showMoodLabel = false }: MimoMascotProps) {
  const st = MOOD_STYLES[mood] || MOOD_STYLES.teaching
  return (
    <div style={{ display: 'inline-flex', flexDirection: 'column', alignItems: 'center', gap: 4, flexShrink: 0 }}>
      <img
        src="/mimo-icon.png"
        alt={`Mimo mascot (${mood})`}
        width={size}
        height={size}
        className={`mimo-mascot ${className}`}
        style={{
          width: size,
          height: size,
          objectFit: 'contain',
          borderRadius: Math.round(size * 0.24),
          boxShadow: `0 0 0 2px ${st.ring}33`,
          display: 'block',
          flexShrink: 0,
        }}
      />
      {showMoodLabel && (
        <span
          style={{
            fontSize: 11,
            fontWeight: 800,
            padding: '2px 8px',
            borderRadius: 999,
            background: st.bg,
            color: st.fg,
            whiteSpace: 'nowrap',
          }}
        >
          {st.label}
        </span>
      )}
    </div>
  )
}

export function MimoLogo({ height = 42 }: { height?: number }) {
  return (
    <img
      src="/mimo-logo.png"
      alt="Mimo"
      style={{
        height,
        width: 'auto',
        maxWidth: '100%',
        objectFit: 'contain',
        display: 'block',
      }}
    />
  )
}
