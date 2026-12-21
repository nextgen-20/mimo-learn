import { useEffect, useState } from 'react'
import { ArrowRight, CheckCircle2, Eye, HelpCircle, Lightbulb, RotateCcw, Sparkles } from 'lucide-react'
import { splitSentences } from '../tts/ttsEngine'
import type { LessonSlide, SlideAttempt } from '../types/mimo'

interface SlideRendererProps {
  slide: LessonSlide
  subject?: string
  attempt?: SlideAttempt
  activeSentenceIndex: number | null
  submitting: boolean
  onSubmitAnswer: (answer: string) => void
  onRequestHint: () => void
  hintText: string | null
}

const SLIDE_BADGE_LABELS: Record<string, { label: string; cls: string }> = {
  introduction: { label: 'Lesson Intro', cls: 'badge-purple' },
  concept_explanation: { label: 'Concept', cls: 'badge-blue' },
  definition: { label: 'Key Definition', cls: 'badge-purple' },
  diagram: { label: 'Visual Diagram', cls: 'badge-mint' },
  comparison: { label: 'Comparison', cls: 'badge-yellow' },
  step_by_step: { label: 'Step-by-Step', cls: 'badge-blue' },
  worked_example: { label: 'Worked Example', cls: 'badge-mint' },
  real_world_application: { label: 'Real World', cls: 'badge-yellow' },
  mcq: { label: 'Quick Quiz (MCQ)', cls: 'badge-pink' },
  true_false: { label: 'True or False', cls: 'badge-pink' },
  short_answer: { label: 'Check Understanding', cls: 'badge-pink' },
  knowledge_check: { label: 'Knowledge Check', cls: 'badge-pink' },
  recap: { label: 'Lesson Recap', cls: 'badge-mint' },
}

function subjectDiagramStyle(subject: string): { accent: string; label: string } {
  const low = subject.toLowerCase()
  if (low.includes('math')) return { accent: '#7956E8', label: 'Mathematical Relation' }
  if (low.includes('phys')) return { accent: '#2563EB', label: 'Physics Force / Motion Sketch' }
  if (low.includes('chem')) return { accent: '#0D9488', label: 'Chemical Process' }
  if (low.includes('bio') || low.includes('sci')) return { accent: '#16A34A', label: 'Scientific Flow' }
  if (low.includes('hist')) return { accent: '#D97706', label: 'Historical Timeline' }
  if (low.includes('geo')) return { accent: '#0891B2', label: 'Geographic Diagram' }
  if (low.includes('english') || low.includes('hindi')) return { accent: '#DB2777', label: 'Language Structure' }
  return { accent: '#7956E8', label: 'Concept Diagram' }
}

export function SlideRenderer({
  slide,
  subject = '',
  attempt,
  activeSentenceIndex,
  submitting,
  onSubmitAnswer,
  onRequestHint,
  hintText,
}: SlideRendererProps) {
  const [textAnswer, setTextAnswer] = useState('')
  const [showSimpler, setShowSimpler] = useState(false)

  const bullets = slide.content?.bullets || []
  const sentences = splitSentences(slide.narration_text)
  const boardLines = bullets.length > 0 ? bullets : sentences
  const isQuestionSlide = ['mcq', 'true_false', 'short_answer', 'knowledge_check'].includes(
    slide.slide_type
  )

  const [revealedCount, setRevealedCount] = useState<number>(1)

  useEffect(() => {
    // Start progressive reveal at 1 line (or all for short question slides)
    setRevealedCount(isQuestionSlide ? Math.max(1, boardLines.length) : 1)
    setTextAnswer('')
    setShowSimpler(false)
  }, [slide.id])

  useEffect(() => {
    if (activeSentenceIndex !== null && activeSentenceIndex + 1 > revealedCount) {
      setRevealedCount(activeSentenceIndex + 1)
    }
  }, [activeSentenceIndex])

  const badge = SLIDE_BADGE_LABELS[slide.slide_type] || { label: slide.slide_type, cls: 'badge-purple' }
  const diagTheme = subjectDiagramStyle(subject)

  const diagramNodes = slide.diagram_spec
    ? slide.diagram_spec
        .split(/->|→/)
        .map((s) => s.trim())
        .filter(Boolean)
    : []

  const visibleLines = boardLines.slice(0, Math.max(1, revealedCount))
  const hasMoreLines = revealedCount < boardLines.length

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Slide Header */}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <span className={`badge ${badge.cls}`}>{badge.label}</span>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {boardLines.length > 1 && (
            <button
              type="button"
              className="btn btn-ghost"
              style={{ minHeight: 30, padding: '2px 10px', fontSize: '0.76rem' }}
              onClick={() => setRevealedCount(hasMoreLines ? boardLines.length : 1)}
            >
              {hasMoreLines ? <Eye size={13} /> : <RotateCcw size={13} />}
              <span>{hasMoreLines ? 'Reveal All' : 'Replay Steps'}</span>
            </button>
          )}
          <span className="badge badge-purple">
            <Sparkles size={12} />{' '}
            {slide.source_origin === 'source_derived' ? 'Verified Curriculum' : 'Mimo Whiteboard'}
          </span>
        </div>
      </div>

      {/* Handwritten Concept Heading */}
      <h2 className="board-handwriting" style={{ fontSize: '1.5rem', fontWeight: 700, lineHeight: 1.25 }}>
        {slide.title}
      </h2>

      {/* Handwritten Formula with Red Hand-Drawn Circle Annotation */}
      {slide.content?.formula && (
        <div style={{ padding: '10px 14px', textAlign: 'left' }}>
          <span className="board-handwriting board-circled" style={{ fontSize: '1.28rem' }}>
            {slide.content.formula}
          </span>
        </div>
      )}

      {/* Comparison Layout */}
      {slide.slide_type === 'comparison' && slide.content?.left && slide.content?.right ? (
        <div className="grid-2">
          <div style={{ padding: 14, borderRadius: 16, background: '#F4F8FF', border: '1px solid #D6E4FF' }}>
            <strong style={{ display: 'block', marginBottom: 6 }}>{slide.content.left.title}</strong>
            <ul className="board-handwriting" style={{ margin: '0 0 0 18px', padding: 0, fontSize: '1.05rem' }}>
              {slide.content.left.points.map((pt, i) => (
                <li key={i} style={{ marginBottom: 4 }}>{pt}</li>
              ))}
            </ul>
          </div>
          <div style={{ padding: 14, borderRadius: 16, background: '#FFFDF5', border: '1px solid #F6E6A9' }}>
            <strong style={{ display: 'block', marginBottom: 6 }}>{slide.content.right.title}</strong>
            <ul className="board-handwriting" style={{ margin: '0 0 0 18px', padding: 0, fontSize: '1.05rem' }}>
              {slide.content.right.points.map((pt, i) => (
                <li key={i} style={{ marginBottom: 4 }}>{pt}</li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}

      {/* Progressive Handwritten Board Explanations */}
      {visibleLines.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {visibleLines.map((line, i) => {
            const isActive = activeSentenceIndex === i
            return (
              <div
                key={i}
                className={`board-line board-handwriting ${isActive ? 'active' : ''}`}
                style={{ fontSize: '1.12rem', lineHeight: 1.5 }}
              >
                {slide.slide_type === 'step_by_step' ? `${i + 1}. ` : '• '}
                {line}
              </div>
            )
          })}
          {hasMoreLines && (
            <button
              type="button"
              className="btn btn-secondary"
              style={{ alignSelf: 'flex-start', minHeight: 36, padding: '4px 14px', fontSize: '0.84rem', marginTop: 4 }}
              onClick={() => setRevealedCount((c) => Math.min(boardLines.length, c + 1))}
            >
              Reveal Next Step ({revealedCount}/{boardLines.length})
            </button>
          )}
        </div>
      )}

      {/* Subject-Aware Visual Diagram (revealed after initial explanation or on diagram slides) */}
      {diagramNodes.length > 0 && (revealedCount >= Math.min(2, boardLines.length) || slide.slide_type === 'diagram') && (
        <div
          style={{
            padding: 16,
            borderRadius: 18,
            background: '#FFFFFF',
            border: `2px dashed ${diagTheme.accent}55`,
            display: 'flex',
            flexDirection: 'column',
            gap: 10,
          }}
        >
          <span className="muted" style={{ fontSize: '0.74rem', fontWeight: 800, color: diagTheme.accent }}>
            {diagTheme.label}
          </span>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'center', gap: 10 }}>
            {diagramNodes.map((node, i) => (
              <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <div
                  className="board-handwriting"
                  style={{
                    padding: '8px 14px',
                    borderRadius: 14,
                    background: '#FFFEFA',
                    border: `2px solid ${diagTheme.accent}`,
                    fontWeight: 700,
                    fontSize: '1rem',
                  }}
                >
                  {node}
                </div>
                {i < diagramNodes.length - 1 && <ArrowRight size={18} color={diagTheme.accent} />}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Interactive Question Area */}
      {isQuestionSlide && (
        <div style={{ padding: 16, borderRadius: 16, border: '2px solid var(--border)', background: '#FFFFFF', display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ fontWeight: 900, fontSize: '1rem' }}>
            {slide.question?.prompt || slide.title}
          </div>

          {slide.slide_type === 'mcq' && Array.isArray(slide.question?.options) && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {slide.question.options.map((opt, idx) => (
                <button
                  key={idx}
                  type="button"
                  className="btn btn-ghost"
                  style={{ justifyContent: 'flex-start', textAlign: 'left' }}
                  disabled={submitting || attempt?.is_correct === 1}
                  onClick={() => onSubmitAnswer(opt)}
                >
                  {opt}
                </button>
              ))}
            </div>
          )}

          {slide.slide_type === 'true_false' && (
            <div style={{ display: 'flex', gap: 10 }}>
              {['True', 'False'].map((choice) => (
                <button
                  key={choice}
                  type="button"
                  className="btn btn-secondary"
                  style={{ flex: 1 }}
                  disabled={submitting || attempt?.is_correct === 1}
                  onClick={() => onSubmitAnswer(choice)}
                >
                  {choice}
                </button>
              ))}
            </div>
          )}

          {(slide.slide_type === 'short_answer' || slide.slide_type === 'knowledge_check') && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (textAnswer.trim()) onSubmitAnswer(textAnswer.trim())
              }}
              style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}
            >
              <input
                type="text"
                className="input"
                style={{ flex: 1, minWidth: 180 }}
                placeholder="Type your answer..."
                value={textAnswer}
                onChange={(e) => setTextAnswer(e.target.value)}
              />
              <button type="submit" className="btn btn-primary" disabled={submitting || !textAnswer.trim() || attempt?.is_correct === 1}>
                {submitting ? 'Checking...' : 'Check Answer'}
              </button>
            </form>
          )}

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            <button
              type="button"
              className="btn btn-ghost"
              style={{ minHeight: 36, fontSize: '0.82rem' }}
              onClick={onRequestHint}
            >
              <HelpCircle size={15} /> Hint
            </button>
            {slide.simpler_explanation && (
              <button
                type="button"
                className="btn btn-ghost"
                style={{ minHeight: 36, fontSize: '0.82rem' }}
                onClick={() => setShowSimpler((v) => !v)}
              >
                <Lightbulb size={15} /> Simpler Explanation
              </button>
            )}
          </div>

          {hintText && (
            <div className="badge badge-yellow" style={{ borderRadius: 12, padding: '8px 12px', display: 'block' }}>
              Hint: {hintText}
            </div>
          )}

          {showSimpler && slide.simpler_explanation && (
            <div style={{ padding: 12, borderRadius: 12, background: 'var(--mint)' }}>
              <strong>Simpler Explanation:</strong> {slide.simpler_explanation}
            </div>
          )}

          {attempt && (
            <div
              style={{
                padding: 12,
                borderRadius: 12,
                background: attempt.is_correct ? 'var(--mint)' : 'var(--pink)',
                fontWeight: 700,
                display: 'flex',
                alignItems: 'center',
                gap: 8,
              }}
            >
              {attempt.is_correct ? <CheckCircle2 size={18} color="#176B45" /> : null}
              <span>{attempt.feedback}{attempt.is_correct === 1 ? ' You’ve got this!' : ' You can try again or ask Mimo for a simpler explanation.'}</span>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
