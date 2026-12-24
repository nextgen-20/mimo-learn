import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Eraser,
  Maximize2,
  Minimize2,
  Pause,
  Pencil,
  Play,
  RotateCcw,
  SkipForward,
  Sparkles,
  Trash2,
  Undo2,
  Volume2,
  VolumeX,
} from 'lucide-react'
import type { WhiteboardElement, WhiteboardPayload } from '../types/mimo'
import { splitSentences, ttsEngine } from '../tts/ttsEngine'
import { MimoMascot } from './MimoMascot'

// three.js is ~500 kB: only fetch it when a lesson actually has a 3D scene.
const Scene3DViewer = React.lazy(() =>
  import('./Scene3DViewer').then((m) => ({ default: m.Scene3DViewer }))
)

interface WhiteboardRendererProps {
  visual: WhiteboardPayload
  language: 'en' | 'hi'
  narrationRate?: number
  voiceURI?: string
  onAnswerUnderstandingQuestion?: (answer: string) => void
  submittingAnswer?: boolean
}

interface SvgStroke {
  id: number
  points: Array<{ x: number; y: number }>
  color: string
  width: number
}

function formatReadableLatex(raw: string): string {
  return raw
    .replace(/\\times|\times/g, '×')
    .replace(/\bimes\b/g, '×')
    .replace(/\\div/g, '÷')
    .replace(/\\cdot/g, '·')
    .replace(/\\rightarrow|\\to/g, '→')
    .replace(/\\leftarrow/g, '←')
    .replace(/\\leq/g, '≤')
    .replace(/\\geq/g, '≥')
    .replace(/\\neq/g, '≠')
    .replace(/\\approx/g, '≈')
    .replace(/\\pi/g, 'π')
    .replace(/\\theta/g, 'θ')
    .replace(/\\Delta/g, 'Δ')
    .replace(/\\frac\{([^}]+)\}\{([^}]+)\}/g, '($1)/($2)')
    .replace(/\^\{([^}]+)\}/g, '^($1)')
    .replace(/[{}]/g, '')
    .trim()
}

function getSvgViewBoxCoords(
  clientX: number,
  clientY: number,
  svg: SVGSVGElement,
): { x: number; y: number } {
  const ctm = svg.getScreenCTM()
  if (ctm) {
    const pt = svg.createSVGPoint()
    pt.x = clientX
    pt.y = clientY
    const transformed = pt.matrixTransform(ctm.inverse())
    return {
      x: Number(transformed.x.toFixed(2)),
      y: Number(transformed.y.toFixed(2)),
    }
  }
  const rect = svg.getBoundingClientRect()
  const vb = svg.viewBox.baseVal
  const w = vb.width || 1000
  const h = vb.height || 600
  return {
    x: Number((((clientX - rect.left) / Math.max(1, rect.width)) * w).toFixed(2)),
    y: Number((((clientY - rect.top) / Math.max(1, rect.height)) * h).toFixed(2)),
  }
}

function strokeToPath(points: Array<{ x: number; y: number }>): string {
  if (points.length === 0) return ''
  if (points.length === 1) {
    const p = points[0]
    return `M${p.x} ${p.y} L${p.x + 0.1} ${p.y + 0.1}`
  }
  return points.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x} ${p.y}`).join(' ')
}

const HANDWRITING_STYLE: React.CSSProperties = {
  fontFamily: "'Kalam', 'Caveat', 'Segoe Script', 'Comic Sans MS', cursive",
}

export const WhiteboardRenderer: React.FC<WhiteboardRendererProps> = ({
  visual,
  language,
  narrationRate = 1,
  voiceURI,
  onAnswerUnderstandingQuestion,
  submittingAnswer = false,
}) => {
  const elements = useMemo(() => visual.elements || [], [visual])
  const [revealedCount, setRevealedCount] = useState<number>(elements.length > 0 ? 1 : 0)
  const [playState, setPlayState] = useState<'idle' | 'playing' | 'paused' | 'completed'>('idle')
  const [showQuestion, setShowQuestion] = useState<boolean>(false)
  const [fullScreen, setFullScreen] = useState<boolean>(false)
  const [ttsError, setTtsError] = useState<string | null>(null)
  const [muteVoice, setMuteVoice] = useState<boolean>(false)
  const [studentReply, setStudentReply] = useState<string>('')

  // Hybrid SVG scratchpad & cursor portal state
  const [drawTool, setDrawTool] = useState<'none' | 'pen' | 'eraser'>('none')
  const [strokes, setStrokes] = useState<SvgStroke[]>([])
  const [activeStroke, setActiveStroke] = useState<SvgStroke | null>(null)
  const [pointerPos, setPointerPos] = useState<{ x: number; y: number } | null>(null)
  const svgRef = useRef<SVGSVGElement | null>(null)
  const drawingPointerIdRef = useRef<number | null>(null)

  // Single cue-driven timeline controller refs
  const timerRef = useRef<number | null>(null)
  const runIdRef = useRef<number>(0)
  const lastCueAtRef = useRef<number>(0)
  const playStateRef = useRef(playState)
  playStateRef.current = playState

  const clearTimelineTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current)
      timerRef.current = null
    }
  }

  // Reset timeline and cancel outdated speech events whenever visual changes
  useEffect(() => {
    runIdRef.current += 1
    clearTimelineTimer()
    ttsEngine.stop()
    setRevealedCount(elements.length > 0 ? 1 : 0)
    setPlayState('idle')
    setShowQuestion(false)
    setTtsError(null)
    setStudentReply('')
    setStrokes([])
    setActiveStroke(null)
    setDrawTool('none')
    return () => {
      runIdRef.current += 1
      clearTimelineTimer()
      ttsEngine.stop()
    }
  }, [visual, elements.length])

  const startTimerDriver = (runId: number) => {
    clearTimelineTimer()
    timerRef.current = window.setInterval(() => {
      if (runIdRef.current !== runId || playStateRef.current !== 'playing') return
      setRevealedCount((prev) => {
        if (prev >= elements.length) {
          clearTimelineTimer()
          setPlayState('completed')
          setShowQuestion(true)
          return prev
        }
        return prev + 1
      })
    }, 1100)
  }

  const handlePlay = () => {
    const runId = ++runIdRef.current
    clearTimelineTimer()
    ttsEngine.stop()
    setTtsError(null)
    setShowQuestion(false)
    setRevealedCount(elements.length > 0 ? 1 : 0)
    setPlayState('playing')
    lastCueAtRef.current = Date.now()

    const canUseTts = !muteVoice && Boolean(visual.narration) && ttsEngine.isSupported()
    if (!canUseTts) {
      startTimerDriver(runId)
      return
    }

    const totalSentences = Math.max(1, splitSentences(visual.narration).length)
    let fallbackTimerStarted = false

    ttsEngine.speak(visual.narration, {
      language,
      rate: narrationRate,
      voiceURI,
      onSentenceStart: (idx: number) => {
        if (runIdRef.current !== runId) return
        const now = Date.now()
        if (now - lastCueAtRef.current < 450) {
          // SpeechSynthesis fired too fast (e.g. headless browser); hand off cleanly to timer driver
          if (!fallbackTimerStarted) {
            fallbackTimerStarted = true
            startTimerDriver(runId)
          }
          return
        }
        lastCueAtRef.current = now
        if (elements.length > 0) {
          const target = Math.min(
            elements.length,
            Math.max(1, Math.ceil(((idx + 1) / totalSentences) * elements.length)),
          )
          setRevealedCount((prev) => Math.max(prev, target))
        }
      },
      onEnd: () => {
        if (runIdRef.current !== runId) return
        setRevealedCount((prev) => {
          if (prev >= elements.length) {
            clearTimelineTimer()
            setPlayState('completed')
            setShowQuestion(true)
            return prev
          }
          if (!fallbackTimerStarted) {
            fallbackTimerStarted = true
            startTimerDriver(runId)
          }
          return prev
        })
      },
      onError: (msg) => {
        if (runIdRef.current !== runId) return
        setTtsError(msg)
        if (!fallbackTimerStarted) {
          fallbackTimerStarted = true
          startTimerDriver(runId)
        }
      },
    })
  }

  const handlePauseResume = () => {
    if (playState === 'playing') {
      setPlayState('paused')
      clearTimelineTimer()
      ttsEngine.pause()
    } else if (playState === 'paused') {
      setPlayState('playing')
      ttsEngine.resume()
      if (muteVoice || !ttsEngine.isSupported() || timerRef.current === null) {
        startTimerDriver(runIdRef.current)
      }
    }
  }

  const handleSkipAnimation = () => {
    runIdRef.current += 1
    clearTimelineTimer()
    ttsEngine.stop()
    setRevealedCount(elements.length)
    setPlayState('completed')
    setShowQuestion(true)
  }

  const handleReplay = () => {
    handlePlay()
  }

  // Hybrid SVG Pointer Drawing (dynamic getScreenCTM / getBoundingClientRect, zero hardcoded scale)
  const eraseNearPoint = (pt: { x: number; y: number }) => {
    const thresholdSq = 28 * 28
    setStrokes((prev) =>
      prev.filter(
        (st) => !st.points.some((p) => (p.x - pt.x) ** 2 + (p.y - pt.y) ** 2 <= thresholdSq),
      ),
    )
  }

  const handleSvgPointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if (drawTool === 'none' || !svgRef.current) return
    e.preventDefault()
    svgRef.current.setPointerCapture(e.pointerId)
    drawingPointerIdRef.current = e.pointerId
    const pt = getSvgViewBoxCoords(e.clientX, e.clientY, svgRef.current)
    setPointerPos(pt)
    if (drawTool === 'eraser') {
      eraseNearPoint(pt)
      return
    }
    setActiveStroke({
      id: Date.now(),
      points: [pt],
      color: '#7956E8',
      width: 3.5,
    })
  }

  const handleSvgPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (drawTool === 'none' || !svgRef.current) return
    const pt = getSvgViewBoxCoords(e.clientX, e.clientY, svgRef.current)
    setPointerPos(pt)
    if (drawingPointerIdRef.current !== e.pointerId) return
    if (drawTool === 'eraser') {
      eraseNearPoint(pt)
      return
    }
    setActiveStroke((prev) => {
      if (!prev) return null
      const last = prev.points[prev.points.length - 1]
      if (last && Math.hypot(pt.x - last.x, pt.y - last.y) < 2) return prev
      return { ...prev, points: [...prev.points, pt] }
    })
  }

  const handleSvgPointerUp = (e: React.PointerEvent<SVGSVGElement>) => {
    if (drawingPointerIdRef.current !== e.pointerId) return
    drawingPointerIdRef.current = null
    if (svgRef.current?.hasPointerCapture(e.pointerId)) {
      svgRef.current.releasePointerCapture(e.pointerId)
    }
    if (activeStroke && activeStroke.points.length > 0) {
      setStrokes((prev) => [...prev, activeStroke])
    }
    setActiveStroke(null)
  }

  const renderElement = (el: WhiteboardElement, index: number) => {
    const isLatest = index === revealedCount - 1 && playState === 'playing'
    const highlightStyle: React.CSSProperties = isLatest
      ? { boxShadow: '0 0 0 2px rgba(121, 86, 232, 0.28)', background: '#FFFDF2' }
      : {}

    switch (el.type) {
      case 'heading':
        return (
          <div key={index} style={{ padding: '4px 8px', borderRadius: 12, ...highlightStyle }}>
            <h3 style={{ ...HANDWRITING_STYLE, margin: 0, fontSize: 22, fontWeight: 700, color: '#4A2EC0' }}>
              {el.text}
            </h3>
            <svg style={{ height: 8, width: 160, color: '#A48AF4', display: 'block' }} viewBox="0 0 160 8" fill="none">
              <path d="M2 5 C 45 2, 115 7, 158 3" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
            </svg>
          </div>
        )

      case 'equation':
        return (
          <div
            key={index}
            style={{
              borderRadius: 16,
              border: '2px solid rgba(121, 86, 232, 0.28)',
              background: '#F4F0FF',
              padding: '10px 14px',
              ...highlightStyle,
            }}
          >
            <p style={{ margin: 0, fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 16, fontWeight: 700, color: '#28243A' }}>
              {formatReadableLatex(el.latex || el.text || '')}
            </p>
            {el.label && <p style={{ margin: '4px 0 0', fontSize: 12, fontWeight: 600, color: '#7956E8' }}>{el.label}</p>}
          </div>
        )

      case 'step':
        return (
          <div key={index} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, borderRadius: 12, padding: '6px 8px', ...highlightStyle }}>
            <span
              style={{
                marginTop: 2,
                display: 'inline-flex',
                height: 24,
                width: 24,
                flexShrink: 0,
                alignItems: 'center',
                justifyContent: 'center',
                borderRadius: 999,
                background: '#7956E8',
                fontSize: 12,
                fontWeight: 700,
                color: '#fff',
              }}
            >
              {index + 1}
            </span>
            <div>
              {el.text && (
                <p style={{ ...HANDWRITING_STYLE, margin: 0, fontSize: 17, color: '#28243A' }}>
                  {el.text}
                </p>
              )}
              {el.latex && (
                <p style={{ margin: '2px 0 0', fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 14, fontWeight: 700, color: '#4A2EC0' }}>
                  {formatReadableLatex(el.latex)}
                </p>
              )}
            </div>
          </div>
        )

      case 'highlight':
        return (
          <div
            key={index}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              borderRadius: 12,
              background: '#FFF0B8',
              padding: '6px 12px',
              ...highlightStyle,
            }}
          >
            <Sparkles size={15} color="#B45309" />
            <span style={{ ...HANDWRITING_STYLE, fontSize: 16, fontWeight: 700, color: '#78350F' }}>
              {el.target || el.text}
            </span>
            {el.label && <span style={{ fontSize: 12, fontWeight: 600, color: '#92400E' }}>— {el.label}</span>}
          </div>
        )

      case 'underline':
        return (
          <div key={index} style={{ padding: '4px 8px', ...highlightStyle }}>
            <span
              style={{
                ...HANDWRITING_STYLE,
                fontSize: 17,
                fontWeight: 700,
                color: '#28243A',
                textDecoration: 'underline wavy #7956E8',
                textUnderlineOffset: 4,
              }}
            >
              {el.target || el.text}
            </span>
          </div>
        )

      case 'annotation':
        return (
          <div
            key={index}
            style={{
              marginLeft: 12,
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              borderRadius: 12,
              border: '1px dashed rgba(239, 68, 68, 0.45)',
              background: '#FFF5F5',
              padding: '6px 12px',
              ...highlightStyle,
            }}
          >
            <span style={{ fontSize: 11, fontWeight: 800, textTransform: 'uppercase', color: '#DC2626' }}>Note</span>
            <p style={{ ...HANDWRITING_STYLE, margin: 0, fontSize: 15, fontWeight: 600, color: '#991B1B' }}>
              {el.text}
            </p>
          </div>
        )

      case 'arrow':
        return (
          <div key={index} style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, padding: '4px 8px', fontSize: 13, ...highlightStyle }}>
            <span style={{ borderRadius: 8, background: '#E2EEFF', padding: '4px 10px', fontWeight: 700, color: '#1E40AF' }}>
              {el.from || 'Concept'}
            </span>
            <span style={{ color: '#7956E8', fontWeight: 700 }}>→ {el.label ? `[${el.label}] →` : ''}</span>
            <span style={{ borderRadius: 8, background: '#DDF6E9', padding: '4px 10px', fontWeight: 700, color: '#166534' }}>
              {el.to || 'Result'}
            </span>
          </div>
        )

      case 'table':
        return (
          <div key={index} style={{ overflowX: 'auto', borderRadius: 12, border: '1px solid #E6E2F8', background: '#fff', ...highlightStyle }}>
            <table style={{ width: '100%', textAlign: 'left', fontSize: 13, borderCollapse: 'collapse' }}>
              {el.headers && el.headers.length > 0 && (
                <thead style={{ background: '#F4F0FF', color: '#4A2EC0' }}>
                  <tr>
                    {el.headers.map((h, i) => (
                      <th key={i} style={{ padding: '8px 12px', fontWeight: 700 }}>{h}</th>
                    ))}
                  </tr>
                </thead>
              )}
              <tbody>
                {(el.rows || []).map((row, rIdx) => (
                  <tr key={rIdx} style={{ borderTop: '1px solid #EFEBFB' }}>
                    {row.map((cell, cIdx) => (
                      <td key={cIdx} style={{ padding: '8px 12px', color: '#28243A' }}>{cell}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )

      case 'chart': {
        const items = el.items || []
        const maxVal = Math.max(1, ...items.map((it) => Number(it.value ?? 0)))
        return (
          <div key={index} style={{ borderRadius: 12, border: '1px solid #E6E2F8', background: '#fff', padding: 12, ...highlightStyle }}>
            {el.label && <p style={{ margin: '0 0 8px', fontSize: 12, fontWeight: 700, color: '#7956E8' }}>{el.label}</p>}
            {items.map((it, i) => {
              const pct = Math.min(100, Math.max(4, Math.round(((it.value ?? 0) / maxVal) * 100)))
              return (
                <div key={i} style={{ marginBottom: 6 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, fontWeight: 600, color: '#28243A' }}>
                    <span>{it.label}</span>
                    <span>{it.value ?? it.text}</span>
                  </div>
                  <div style={{ height: 8, width: '100%', borderRadius: 999, background: '#F3EFFF', overflow: 'hidden' }}>
                    <div style={{ height: '100%', borderRadius: 999, background: '#7956E8', width: `${pct}%` }} />
                  </div>
                </div>
              )
            })}
          </div>
        )
      }

      case 'flowchart':
        return (
          <div key={index} style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, borderRadius: 12, background: '#F8F7FF', padding: 12, border: '1px solid #E6E2F8', ...highlightStyle }}>
            {(el.nodes || []).map((node, nIdx) => (
              <React.Fragment key={node.id || nIdx}>
                <div style={{ borderRadius: 10, border: '1px solid #C9BDF9', background: '#fff', padding: '5px 10px', fontSize: 12, fontWeight: 700, color: '#28243A' }}>
                  {node.label}
                </div>
                {nIdx < (el.nodes?.length || 0) - 1 && <span style={{ fontWeight: 700, color: '#7956E8' }}>→</span>}
              </React.Fragment>
            ))}
          </div>
        )

      case 'diagram':
        return (
          <div key={index} style={{ borderRadius: 12, border: '1px solid #C9BDF9', background: '#F8F7FF', padding: 12, ...highlightStyle }}>
            <p style={{ margin: '0 0 4px', fontSize: 12, fontWeight: 700, color: '#7956E8' }}>2D Diagram</p>
            <p style={{ ...HANDWRITING_STYLE, margin: 0, fontSize: 16, color: '#28243A' }}>
              {el.text || el.label}
            </p>
          </div>
        )

      case 'text':
      default:
        return (
          <p key={index} style={{ ...HANDWRITING_STYLE, margin: 0, fontSize: 17, lineHeight: 1.55, color: '#28243A', padding: '4px 8px', borderRadius: 8, ...highlightStyle }}>
            {el.text}
          </p>
        )
    }
  }

  const renderTransportControls = (compactDock: boolean) => (
    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6 }}>
      {(playState === 'idle' || playState === 'completed') && (
        <button
          type="button"
          onClick={handlePlay}
          className="btn btn-primary"
          style={{ minHeight: 34, padding: '4px 12px', fontSize: 12 }}
        >
          <Play size={14} /> {playState === 'completed' ? 'Replay' : 'Play'}
        </button>
      )}

      {(playState === 'playing' || playState === 'paused') && (
        <>
          <button
            type="button"
            onClick={handlePauseResume}
            className="btn btn-primary"
            style={{ minHeight: 34, padding: '4px 12px', fontSize: 12 }}
          >
            {playState === 'playing' ? (
              <>
                <Pause size={14} /> Pause
              </>
            ) : (
              <>
                <Play size={14} /> Resume
              </>
            )}
          </button>
          <button
            type="button"
            onClick={handleReplay}
            className="btn btn-secondary"
            style={{ minHeight: 34, padding: '4px 10px', fontSize: 12 }}
          >
            <RotateCcw size={14} /> Replay
          </button>
          <button
            type="button"
            onClick={handleSkipAnimation}
            className="btn btn-secondary"
            style={{ minHeight: 34, padding: '4px 10px', fontSize: 12 }}
          >
            <SkipForward size={14} /> Skip
          </button>
        </>
      )}

      <button
        type="button"
        onClick={() => setDrawTool((t) => (t === 'pen' ? 'none' : 'pen'))}
        title="Draw on whiteboard"
        className={`btn ${drawTool === 'pen' ? 'btn-primary' : 'btn-secondary'}`}
        style={{ minHeight: 34, padding: '4px 10px', fontSize: 12 }}
      >
        <Pencil size={14} /> {compactDock ? '' : 'Pen'}
      </button>
      <button
        type="button"
        onClick={() => setDrawTool((t) => (t === 'eraser' ? 'none' : 'eraser'))}
        title="Erase ink"
        className={`btn ${drawTool === 'eraser' ? 'btn-primary' : 'btn-secondary'}`}
        style={{ minHeight: 34, padding: '4px 10px', fontSize: 12 }}
      >
        <Eraser size={14} />
      </button>
      {strokes.length > 0 && (
        <>
          <button
            type="button"
            onClick={() => setStrokes((prev) => prev.slice(0, -1))}
            title="Undo stroke"
            className="btn btn-ghost"
            style={{ minHeight: 34, padding: '4px 8px' }}
          >
            <Undo2 size={14} />
          </button>
          <button
            type="button"
            onClick={() => setStrokes([])}
            title="Clear drawing"
            className="btn btn-ghost"
            style={{ minHeight: 34, padding: '4px 8px' }}
          >
            <Trash2 size={14} />
          </button>
        </>
      )}

      <button
        type="button"
        onClick={() => {
          const nextMute = !muteVoice
          setMuteVoice(nextMute)
          if (nextMute) ttsEngine.stop()
        }}
        title={muteVoice ? 'Unmute narration' : 'Mute narration'}
        className="btn btn-ghost"
        style={{ minHeight: 34, padding: '4px 8px' }}
      >
        {muteVoice ? <VolumeX size={16} /> : <Volume2 size={16} />}
      </button>

      <button
        type="button"
        onClick={() => {
          const nextFull = !fullScreen
          setFullScreen(nextFull)
          if (nextFull && playState === 'idle') {
            setTimeout(() => handlePlay(), 80)
          }
        }}
        className="btn btn-secondary"
        style={{ minHeight: 34, padding: '4px 12px', fontSize: 12 }}
      >
        {fullScreen ? (
          <>
            <Minimize2 size={14} /> Exit Full Screen
          </>
        ) : (
          <>
            <Maximize2 size={14} /> Full-Screen Play
          </>
        )}
      </button>
    </div>
  )

  const boardContent = (isModal: boolean) => (
    <div
      style={
        isModal
          ? {
              width: '100%',
              maxWidth: 1180,
              height: '92vh',
              position: 'relative',
              display: 'flex',
              flexDirection: 'column',
              borderRadius: 24,
              background: '#FFFEFA',
              border: '1px solid #E6E2F8',
              boxShadow: '0 24px 60px rgba(20, 14, 48, 0.35)',
              overflow: 'hidden',
            }
          : {
              display: 'flex',
              flexDirection: 'column',
              borderRadius: 24,
              background: '#FFFEFA',
              border: '1px solid #E6E2F8',
              boxShadow: '0 4px 16px rgba(40, 36, 58, 0.06)',
              overflow: 'hidden',
            }
      }
    >
      {/* Top Transport Bar */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 10,
          background: '#F8F7FF',
          padding: '10px 16px',
          borderBottom: '1px solid #EFEBFB',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
          <MimoMascot
            mood={playState === 'playing' ? 'explaining' : showQuestion ? 'thinking' : 'teaching'}
            size={42}
          />
          <div style={{ minWidth: 0 }}>
            <p style={{ margin: 0, fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: '#7956E8' }}>
              Live AI Whiteboard · {language === 'hi' ? 'Hindi' : 'English'}
            </p>
            <h2 style={{ margin: 0, fontSize: 15, fontWeight: 800, color: '#28243A' }}>{visual.slide_title}</h2>
          </div>
        </div>

        {!isModal && renderTransportControls(false)}
      </div>

      {ttsError && (
        <div style={{ background: '#FFF0B8', padding: '6px 16px', fontSize: 12, fontWeight: 600, color: '#92400E' }}>
          Voice narration note: {ttsError}. Visual whiteboard writing continues normally.
        </div>
      )}

      {/* Main Split Board: Handwriting Whiteboard + Hybrid SVG Overlay + 3D Interactive Scene */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: isModal ? 'repeat(auto-fit, minmax(280px, 1fr))' : 'minmax(0, 1fr)',
          gap: 16,
          padding: isModal ? '18px 18px 80px' : 14,
          flex: isModal ? 1 : undefined,
          overflowY: isModal ? 'auto' : undefined,
          maxWidth: '100%',
          backgroundImage: 'radial-gradient(#e9e4fa 1px, transparent 1px)',
          backgroundSize: '20px 20px',
        }}
      >
        <div className="whiteboard-stage" style={{ display: 'flex', flexDirection: 'column', gap: 12, padding: 8, minWidth: 0, maxWidth: '100%' }}>
          {elements.slice(0, revealedCount).map((el, idx) => renderElement(el, idx))}

          {revealedCount < elements.length && (
            <button
              type="button"
              onClick={handleSkipAnimation}
              className="btn btn-ghost"
              style={{ alignSelf: 'flex-start', padding: '4px 8px', fontSize: 12, color: '#7956E8' }}
            >
              Reveal remaining {elements.length - revealedCount} board steps →
            </button>
          )}

          {showQuestion && visual.understanding_question && (
            <div
              style={{
                marginTop: 8,
                borderRadius: 16,
                border: '2px solid rgba(121, 86, 232, 0.35)',
                background: '#F3EFFF',
                padding: 14,
                display: 'flex',
                flexDirection: 'column',
                gap: 10,
              }}
            >
              <p style={{ margin: 0, fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: '#7956E8' }}>
                Check Your Understanding
              </p>
              <p style={{ margin: 0, fontSize: 15, fontWeight: 700, color: '#28243A' }}>{visual.understanding_question}</p>
              {onAnswerUnderstandingQuestion && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  <input
                    type="text"
                    value={studentReply}
                    onChange={(e) => setStudentReply(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && studentReply.trim() && !submittingAnswer) {
                        onAnswerUnderstandingQuestion(studentReply.trim())
                        setStudentReply('')
                      }
                    }}
                    placeholder="Type your answer for Mimo..."
                    className="input"
                    style={{ flex: '1 1 160px', minWidth: 0, maxWidth: '100%' }}
                  />
                  <button
                    type="button"
                    disabled={!studentReply.trim() || submittingAnswer}
                    onClick={() => {
                      if (!studentReply.trim()) return
                      onAnswerUnderstandingQuestion(studentReply.trim())
                      setStudentReply('')
                    }}
                    className="btn btn-primary"
                  >
                    {submittingAnswer ? 'Checking...' : 'Answer Mimo'}
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Hybrid SVG Annotation & Student Scratchpad Overlay */}
          <svg
            ref={svgRef}
            viewBox="0 0 1000 600"
            preserveAspectRatio="none"
            onPointerDown={handleSvgPointerDown}
            onPointerMove={handleSvgPointerMove}
            onPointerUp={handleSvgPointerUp}
            onPointerCancel={handleSvgPointerUp}
            onPointerLeave={() => setPointerPos(null)}
            style={{
              position: 'absolute',
              inset: 0,
              width: '100%',
              height: '100%',
              pointerEvents: drawTool === 'none' ? 'none' : 'auto',
              touchAction: drawTool === 'none' ? 'auto' : 'none',
              cursor: drawTool === 'pen' ? 'crosshair' : drawTool === 'eraser' ? 'cell' : 'default',
              zIndex: 10,
            }}
          >
            {strokes.map((st) => (
              <path
                key={st.id}
                d={strokeToPath(st.points)}
                stroke={st.color}
                strokeWidth={st.width}
                strokeLinecap="round"
                strokeLinejoin="round"
                fill="none"
              />
            ))}
            {activeStroke && (
              <path
                d={strokeToPath(activeStroke.points)}
                stroke={activeStroke.color}
                strokeWidth={activeStroke.width}
                strokeLinecap="round"
                strokeLinejoin="round"
                fill="none"
              />
            )}
            {/* Non-interactive cursor portal indicator */}
            {drawTool !== 'none' && pointerPos && (
              <circle
                cx={pointerPos.x}
                cy={pointerPos.y}
                r={drawTool === 'eraser' ? 18 : 6}
                fill={drawTool === 'eraser' ? 'rgba(239, 68, 68, 0.14)' : 'rgba(121, 86, 232, 0.35)'}
                stroke={drawTool === 'eraser' ? '#EF4444' : '#7956E8'}
                strokeWidth={2}
                style={{ pointerEvents: 'none' }}
              />
            )}
          </svg>
        </div>

        <div style={{ minWidth: 0, maxWidth: '100%' }}>
          <React.Suspense
            fallback={
              <div role="status" style={{ padding: 24, textAlign: 'center', color: '#5d5873', fontSize: '0.9rem' }}>
                Loading 3D scene…
              </div>
            }
          >
            <Scene3DViewer scene={visual.scene_3d} compact={!isModal} />
          </React.Suspense>
        </div>
      </div>

      {/* Floating Glass Playback Dock in Full-Screen Mode */}
      {isModal && (
        <div
          style={{
            position: 'absolute',
            bottom: 14,
            left: '50%',
            transform: 'translateX(-50%)',
            zIndex: 30,
            maxWidth: '94%',
          }}
        >
          <div className="glass-playback-dock">{renderTransportControls(true)}</div>
        </div>
      )}
    </div>
  )

  return fullScreen ? (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Full-Screen AI Whiteboard"
      style={{
        position: 'fixed',
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        zIndex: 9999,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'rgba(31, 27, 46, 0.82)',
        backdropFilter: 'blur(4px)',
        padding: 16,
      }}
    >
      {boardContent(true)}
    </div>
  ) : (
    boardContent(false)
  )
}
