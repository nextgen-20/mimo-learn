import React from 'react'
import {
  Atom,
  BookOpen,
  BookOpenText,
  Calculator,
  Compass,
  Cpu,
  FlaskConical,
  Globe2,
  GraduationCap,
  HeartHandshake,
  Landmark,
  Languages,
  Leaf,
  Music,
  Palette,
} from 'lucide-react'

interface SubjectTheme {
  bg: string
  fg: string
  Icon: React.ComponentType<{ size?: number; strokeWidth?: number }>
}

function getSubjectTheme(subject: string): SubjectTheme {
  const s = (subject || '').toLowerCase()

  if (s.includes('math')) {
    return { bg: '#EDE8FF', fg: '#6D44E5', Icon: Calculator }
  }
  if (s.includes('phys')) {
    return { bg: '#E2EEFF', fg: '#2563EB', Icon: Atom }
  }
  if (s.includes('chem')) {
    return { bg: '#CCFBF1', fg: '#0D9488', Icon: FlaskConical }
  }
  if (s.includes('bio') || s.includes('botany') || s.includes('zoology')) {
    return { bg: '#DCFCE7', fg: '#15803D', Icon: Leaf }
  }
  if (s.includes('social')) {
    return { bg: '#E0F2FE', fg: '#0369A1', Icon: Globe2 }
  }
  if (s.includes('science') || s.includes('evs') || s.includes('environ')) {
    return { bg: '#DDF6E9', fg: '#16A34A', Icon: FlaskConical }
  }
  if (s.includes('ai') || s.includes('comput') || s.includes('coding') || s.includes('ict') || s.includes('tech')) {
    return { bg: '#F3E8FF', fg: '#7E22CE', Icon: Cpu }
  }
  if (s.includes('english') || s.includes('grammar') || s.includes('lit')) {
    return { bg: '#FFF0B8', fg: '#B45309', Icon: BookOpenText }
  }
  if (s.includes('hindi') || s.includes('sanskrit') || s.includes('urdu') || s.includes('lang')) {
    return { bg: '#FFEDD5', fg: '#C2410C', Icon: Languages }
  }
  if (s.includes('hist') || s.includes('civic') || s.includes('pol')) {
    return { bg: '#FEF3C7', fg: '#B45309', Icon: Landmark }
  }
  if (s.includes('geo') || s.includes('social') || s.includes('sst') || s.includes('econ')) {
    return { bg: '#E0F2FE', fg: '#0369A1', Icon: Globe2 }
  }
  if (s.includes('art') || s.includes('draw') || s.includes('craft')) {
    return { bg: '#FFE2ED', fg: '#BE185D', Icon: Palette }
  }
  if (s.includes('music')) {
    return { bg: '#FFE4E6', fg: '#E11D48', Icon: Music }
  }
  if (s.includes('gk') || s.includes('general') || s.includes('current')) {
    return { bg: '#F1F5F9', fg: '#475569', Icon: Compass }
  }
  if (s.includes('moral') || s.includes('value') || s.includes('life')) {
    return { bg: '#FCE7F3', fg: '#9D174D', Icon: HeartHandshake }
  }
  if (s.includes('nursery') || s.includes('kg') || s.includes('rhymes')) {
    return { bg: '#FEF9C3', fg: '#A16207', Icon: GraduationCap }
  }
  return { bg: '#EDE8FF', fg: '#7956E8', Icon: BookOpen }
}

/** Mix a hex colour toward white so dark brand tones stay legible on the dark UI. */
function lift(hex: string, amount = 0.5): string {
  const n = parseInt(hex.slice(1), 16)
  const mix = (c: number) => Math.round(c + (255 - c) * amount)
  return `rgb(${mix((n >> 16) & 255)}, ${mix((n >> 8) & 255)}, ${mix(n & 255)})`
}

function tint(hex: string, alpha = 0.18): string {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`
}

export const SubjectIcon: React.FC<{ subject: string; size?: number }> = ({ subject, size = 20 }) => {
  const { fg, Icon } = getSubjectTheme(subject)
  return (
    <div
      className="subject-icon-box"
      aria-hidden="true"
      style={{
        background: tint(fg),
        color: lift(fg),
      }}
    >
      <Icon size={size} strokeWidth={2.2} />
    </div>
  )
}
