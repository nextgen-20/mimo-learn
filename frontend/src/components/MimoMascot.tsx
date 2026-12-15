import type { MascotMood } from '../types/mimo'

interface MimoMascotProps {
  mood?: MascotMood
  size?: number
  className?: string
}

export function MimoMascot({ mood = 'teaching', size = 84, className = '' }: MimoMascotProps) {
  return (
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
        display: 'block',
        flexShrink: 0,
      }}
    />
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
