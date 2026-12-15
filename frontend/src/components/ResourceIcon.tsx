import {
  Award,
  Book,
  BookOpen,
  ClipboardCheck,
  FileCheck2,
  FileQuestion,
  Headphones,
  Lightbulb,
  Newspaper,
  NotebookPen,
  PlayCircle,
} from 'lucide-react'

interface ResourceStyle {
  bg: string
  Icon: typeof BookOpen
}

const RESOURCE_STYLES: Record<string, ResourceStyle> = {
  video: { bg: '#EF4444', Icon: PlayCircle },
  vimeo: { bg: '#EF4444', Icon: PlayCircle },
  flipbook: { bg: '#7956E8', Icon: BookOpen },
  worksheet: { bg: '#2563EB', Icon: ClipboardCheck },
  'lesson-plan': { bg: '#0D9488', Icon: NotebookPen },
  'detailed-solution': { bg: '#D97706', Icon: Lightbulb },
  workbook: { bg: '#4F46E5', Icon: Book },
  hpc: { bg: '#DB2777', Icon: Award },
  'question-paper': { bg: '#EA580C', Icon: FileQuestion },
  'test-paper-solution': { bg: '#16A34A', Icon: FileCheck2 },
  audio: { bg: '#0891B2', Icon: Headphones },
  'current-affairs': { bg: '#475569', Icon: Newspaper },
}

export function ResourceIcon({ type, size = 38 }: { type: string; size?: number }) {
  const cfg = RESOURCE_STYLES[type] || { bg: '#475569', Icon: BookOpen }
  const Icon = cfg.Icon
  const iconSize = Math.round(size * 0.52)

  return (
    <div
      aria-hidden="true"
      style={{
        width: size,
        height: size,
        borderRadius: Math.round(size * 0.28),
        background: cfg.bg,
        color: '#FFFFFF',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        flexShrink: 0,
        boxShadow: '0 3px 8px rgba(40, 36, 58, 0.14)',
      }}
    >
      <Icon size={iconSize} fill="currentColor" strokeWidth={1.8} />
    </div>
  )
}
