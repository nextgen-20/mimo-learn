import { useEffect, useState } from 'react'
import { CheckCircle2, Eye, HelpCircle, Lightbulb, RotateCcw, XCircle } from 'lucide-react'
import { splitSentences } from '../tts/ttsEngine'
import type { LessonSlide, SlideAttempt } from '../types/mimo'
import { FlowDiagram } from './FlowDiagram'
import { Formula } from './MathText'
import { renderInline } from './RichText'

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

const SLIDE_TAGS: Record<string, { label: string; tone: '' | 'is-question' | 'is-example' | 'is-visual' }> = {
  introduction: { label: 'Introduction', tone: '' },
  concept_explanation: { label: 'Concept', tone: '' },
  definition: { label: 'Key definition', tone: '' },
  diagram: { label: 'Diagram', tone: 'is-visual' },
  comparison: { label: 'Comparison', tone: 'is-visual' },
  step_by_step: { label: 'Step by step', tone: '' },
  worked_example: { label: 'Worked example', tone: 'is-example' },
  real_world_application: { label: 'In the real world', tone: 'is-example' },
  mcq: { label: 'Quick check', tone: 'is-question' },
  true_false: { label: 'True or false', tone: 'is-question' },
  short_answer: { label: 'Your turn', tone: 'is-question' },
  knowledge_check: { label: 'Knowledge check', tone: 'is-question' },
  recap: { label: 'Recap', tone: 'is-example' },
}

/** Accent colour for process diagrams, chosen per subject so a physics flow reads differently from a biology one. */
function subjectDiagramStyle(subject: string): { accent: string; label: string } {
  const low = subject.toLowerCase()
  if (low.includes('math')) return { accent: '#6a4bd6', label: 'How the idea fits together' }
  if (low.includes('phys')) return { accent: '#1d5fd1', label: 'Cause and effect' }
  if (low.includes('chem')) return { accent: '#0b7f74', label: 'Process' }
  if (low.includes('bio') || low.includes('sci')) return { accent: '#1f7d3f', label: 'How it flows' }
  if (low.includes('hist')) return { accent: '#a85a08', label: 'Sequence of events' }
  if (low.includes('geo')) return { accent: '#0a7a94', label: 'How it connects' }
  if (low.includes('english') || low.includes('hindi')) return { accent: '#b0225f', label: 'Structure' }
  return { accent: '#6a4bd6', label: 'Concept map' }
}

const QUESTION_TYPES = ['mcq', 'true_false', 'short_answer', 'knowledge_check']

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
  const isQuestionSlide = QUESTION_TYPES.includes(slide.slide_type)
  // On question slides the narration is just the prompt read aloud; the prompt is already shown in the question card.
  const boardLines = bullets.length > 0 ? bullets : isQuestionSlide ? [] : sentences
  const answered = attempt?.is_correct === 1

  const [revealedCount, setRevealedCount] = useState<number>(1)

  useEffect(() => {
    // Teaching slides reveal line by line; question slides show everything at once.
    setRevealedCount(isQuestionSlide ? Math.max(1, boardLines.length) : 1)
    setTextAnswer('')
    setShowSimpler(false)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slide.id])

  useEffect(() => {
    if (activeSentenceIndex !== null && activeSentenceIndex + 1 > revealedCount) {
      setRevealedCount(activeSentenceIndex + 1)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSentenceIndex])

  const tag = SLIDE_TAGS[slide.slide_type] || { label: slide.slide_type.replace(/_/g, ' '), tone: '' as const }
  const diagTheme = subjectDiagramStyle(subject)
  const diagramNodes = slide.diagram_spec
    ? slide.diagram_spec.split(/->|→/).map((s) => s.trim()).filter(Boolean)
    : []

  const visibleLines = boardLines.slice(0, Math.max(1, revealedCount))
  const hasMoreLines = revealedCount < boardLines.length
  const showDiagram =
    diagramNodes.length > 1 && (revealedCount >= Math.min(2, boardLines.length) || slide.slide_type === 'diagram')

  const options = slide.slide_type === 'true_false' ? ['True', 'False'] : slide.question?.options || []
  const picked = attempt?.student_answer

  return (
    <article className="board" aria-labelledby={`slide-title-${slide.id}`}>
      <div className="board-kicker">
        <span className={`board-tag ${tag.tone}`}>{tag.label}</span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: '0.74rem', color: 'var(--ink-muted)' }}>
            {slide.source_origin === 'source_derived' ? 'From your curriculum' : 'Written by Mimo'}
          </span>
          {boardLines.length > 1 && !isQuestionSlide && (
            <button
              type="button"
              className="board-btn"
              style={{ minHeight: 30, padding: '2px 10px', fontSize: '0.78rem' }}
              onClick={() => setRevealedCount(hasMoreLines ? boardLines.length : 1)}
            >
              {hasMoreLines ? <Eye size={13} aria-hidden="true" /> : <RotateCcw size={13} aria-hidden="true" />}
              {hasMoreLines ? 'Show all' : 'Replay'}
            </button>
          )}
        </span>
      </div>

      <h2 id={`slide-title-${slide.id}`} className="board-title">{slide.title}</h2>

      {slide.content?.formula && (
        <div className="board-formula" aria-label={`Formula: ${slide.content.formula}`}>
          <Formula source={slide.content.formula} />
        </div>
      )}

      {slide.slide_type === 'comparison' && slide.content?.left && slide.content?.right && (
        <div className="board-compare">
          {[slide.content.left, slide.content.right].map((side, i) => (
            <div key={i}>
              <strong>{side.title}</strong>
              <ul>{side.points.map((pt, j) => <li key={j}>{renderInline(pt)}</li>)}</ul>
            </div>
          ))}
        </div>
      )}

      {visibleLines.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }} aria-live="polite">
          {visibleLines.map((line, i) => (
            <div key={i} className={`board-line board-handwriting ${activeSentenceIndex === i ? 'active' : ''}`}>
              <span className="board-line-mark" aria-hidden="true">{slide.slide_type === 'step_by_step' ? i + 1 : '•'}</span>
              <span>{renderInline(line)}</span>
            </div>
          ))}
          {hasMoreLines && !isQuestionSlide && (
            <button
              type="button"
              className="board-btn primary"
              style={{ alignSelf: 'flex-start', marginTop: 6 }}
              onClick={() => setRevealedCount((c) => Math.min(boardLines.length, c + 1))}
            >
              Next point ({revealedCount}/{boardLines.length})
            </button>
          )}
        </div>
      )}

      {showDiagram && <FlowDiagram nodes={diagramNodes} accent={diagTheme.accent} label={diagTheme.label} />}

      {isQuestionSlide && (
        <div className="q-card">
          <div className="q-prompt">{renderInline(slide.question?.prompt || slide.title)}</div>

          {options.length > 0 && (
            <div className="q-options" role="group" aria-label="Answer choices">
              {options.map((opt, idx) => {
                const isPicked = picked === opt
                const state = isPicked ? (attempt?.is_correct === 1 ? 'is-right' : 'is-wrong') : ''
                return (
                  <button
                    key={idx}
                    type="button"
                    className={`q-option ${state}`}
                    disabled={submitting || answered}
                    aria-pressed={isPicked}
                    onClick={() => onSubmitAnswer(opt)}
                  >
                    <span className="q-letter" aria-hidden="true">{String.fromCharCode(65 + idx)}</span>
                    <span>{renderInline(opt)}</span>
                  </button>
                )
              })}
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
              <label className="sr-only" htmlFor={`answer-${slide.id}`}>Your answer</label>
              <input
                id={`answer-${slide.id}`}
                type="text"
                className="input"
                style={{ flex: 1, minWidth: 180 }}
                placeholder="Type your answer…"
                value={textAnswer}
                onChange={(e) => setTextAnswer(e.target.value)}
                disabled={answered}
              />
              <button type="submit" className="board-btn primary" disabled={submitting || !textAnswer.trim() || answered}>
                {submitting ? 'Checking…' : 'Check answer'}
              </button>
            </form>
          )}

          {attempt && (
            <div className={`q-feedback ${attempt.is_correct ? 'ok' : 'no'}`} role="status">
              {attempt.is_correct ? <CheckCircle2 size={18} aria-hidden="true" /> : <XCircle size={18} aria-hidden="true" />}
              <span>
                {attempt.feedback}
                {attempt.is_correct !== 1 && ' Try again, ask for a hint, or open Ask Mimo.'}
              </span>
            </div>
          )}

          {!answered && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              <button type="button" className="board-btn" onClick={onRequestHint}>
                <HelpCircle size={15} aria-hidden="true" /> Hint
              </button>
              {slide.simpler_explanation && (
                <button type="button" className="board-btn" aria-expanded={showSimpler} onClick={() => setShowSimpler((v) => !v)}>
                  <Lightbulb size={15} aria-hidden="true" /> Simpler explanation
                </button>
              )}
            </div>
          )}

          {hintText && !answered && <div className="board-hint"><strong>Hint:</strong> {hintText}</div>}
          {showSimpler && slide.simpler_explanation && (
            <div className="board-simple"><strong>In simpler words:</strong> {slide.simpler_explanation}</div>
          )}
        </div>
      )}
    </article>
  )
}
