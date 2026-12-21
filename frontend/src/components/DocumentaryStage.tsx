import React, { useEffect, useRef, useState } from 'react'
import {
  Captions,
  Loader2,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  RotateCcw,
  SkipBack,
  SkipForward,
  Sparkles,
  Volume2,
} from 'lucide-react'
import type { Scene3DSpec } from '../types/mimo'
import { Scene3DViewer } from './Scene3DViewer'

export interface DocumentaryStageProps {
  title: string
  subtitle: string
  badgeLabel: string
  visualMedium: string
  openingHook?: string
  captions: string[]
  highlightedTerms?: string[]
  realWorldExample?: string
  diagramNodes?: string[]
  scene3d?: Scene3DSpec | null
  show3d: boolean
  onShow3dChange: (show: boolean) => void
  activeCaptionIndex: number
  playingState: 'idle' | 'loading' | 'playing' | 'paused'
  audioProviderLabel?: string
  audioNotice?: string | null
  playbackRate: number
  onPlaybackRateChange: (rate: number) => void
  onPlayPause: () => void
  onReplay: () => void
  onPrevScene?: () => void
  onNextScene?: () => void
  canPrev?: boolean
  canNext?: boolean
  progressPct: number
  voiceOptions?: Array<{ id: string; label: string }>
  selectedVoiceId?: string
  onVoiceChange?: (voiceId: string) => void
}

export const DocumentaryStage: React.FC<DocumentaryStageProps> = ({
  title,
  subtitle,
  badgeLabel,
  visualMedium,
  openingHook,
  captions,
  highlightedTerms = [],
  realWorldExample,
  diagramNodes = [],
  scene3d,
  show3d,
  onShow3dChange,
  activeCaptionIndex,
  playingState,
  audioProviderLabel,
  audioNotice,
  playbackRate,
  onPlaybackRateChange,
  onPlayPause,
  onReplay,
  onPrevScene,
  onNextScene,
  canPrev = false,
  canNext = false,
  progressPct,
  voiceOptions = [],
  selectedVoiceId = '',
  onVoiceChange,
}) => {
  const stageRef = useRef<HTMLDivElement | null>(null)
  const [isFullscreen, setIsFullscreen] = useState(false)
  const [showCaptions, setShowCaptions] = useState(true)

  useEffect(() => {
    const onFsChange = () => {
      setIsFullscreen(Boolean(document.fullscreenElement))
    }
    document.addEventListener('fullscreenchange', onFsChange)
    return () => document.removeEventListener('fullscreenchange', onFsChange)
  }, [])

  const toggleFullscreen = async () => {
    try {
      if (!document.fullscreenElement && stageRef.current?.requestFullscreen) {
        await stageRef.current.requestFullscreen()
      } else if (document.fullscreenElement) {
        await document.exitFullscreen()
      }
    } catch {
      // Fallback: ignore if browser blocks fullscreen in non-gesture context
    }
  }

  const activeCaption = captions[activeCaptionIndex] || captions[0] || ''

  const renderHighlightedCaption = (text: string) => {
    if (!text || highlightedTerms.length === 0) return text
    const terms = highlightedTerms.filter((t) => t && t.trim().length > 2)
    if (terms.length === 0) return text
    const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    const regex = new RegExp(`(${escaped.join('|')})`, 'gi')
    const parts = text.split(regex)
    return parts.map((part, i) =>
      terms.some((t) => t.toLowerCase() === part.toLowerCase()) ? (
        <mark
          key={i}
          style={{
            background: '#FFF0B8',
            color: '#28243A',
            padding: '1px 5px',
            borderRadius: 6,
            fontWeight: 800,
          }}
        >
          {part}
        </mark>
      ) : (
        <React.Fragment key={i}>{part}</React.Fragment>
      ),
    )
  }

  return (
    <div
      ref={stageRef}
      style={{
        borderRadius: isFullscreen ? 0 : 20,
        overflow: 'hidden',
        background: '#171426',
        color: '#F8F7FF',
        border: '1px solid #2E274D',
        boxShadow: '0 14px 36px rgba(40, 36, 58, 0.16)',
        display: 'flex',
        flexDirection: 'column',
      }}
    >
      {/* Top Theater Header */}
      <div
        style={{
          padding: '10px 16px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 8,
          background: 'rgba(255,255,255,0.04)',
          borderBottom: '1px solid rgba(255,255,255,0.08)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <span
            style={{
              fontSize: '0.74rem',
              fontWeight: 800,
              padding: '3px 10px',
              borderRadius: 999,
              background: '#7956E8',
              color: '#fff',
            }}
          >
            {badgeLabel}
          </span>
          <span style={{ fontSize: '0.76rem', color: '#C9C2E8', fontWeight: 700 }}>{subtitle}</span>
        </div>
        {audioProviderLabel && (
          <span style={{ fontSize: '0.72rem', color: '#A48AF4', fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <Volume2 size={13} /> {audioProviderLabel}
          </span>
        )}
      </div>

      {/* Main Cinematic Visual Canvas */}
      <div
        style={{
          position: 'relative',
          padding: '18px 20px',
          minHeight: isFullscreen ? '68vh' : 290,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          gap: 14,
          background: 'radial-gradient(circle at top right, rgba(121,86,232,0.22), transparent 55%), #171426',
        }}
      >
        <div>
          {openingHook && (
            <div
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '5px 12px',
                borderRadius: 10,
                background: 'rgba(255, 240, 184, 0.14)',
                border: '1px solid rgba(255, 240, 184, 0.35)',
                color: '#FFF0B8',
                fontSize: '0.82rem',
                fontWeight: 700,
                marginBottom: 10,
              }}
            >
              <Sparkles size={14} /> {openingHook}
            </div>
          )}
          <h3 style={{ margin: 0, fontSize: '1.22rem', fontWeight: 900, color: '#FFFFFF' }}>{title}</h3>
        </div>

        {/* Visual Medium Renderer */}
        {scene3d && show3d ? (
          <div style={{ background: 'rgba(19, 14, 38, 0.9)', color: 'var(--text)', borderRadius: 14, padding: 6 }}>
            <Scene3DViewer
              scene={scene3d}
              autoPlaySegment
              onSegmentComplete={() => onShow3dChange(false)}
            />
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {diagramNodes.length > 0 && (
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  alignItems: 'center',
                  gap: 10,
                  padding: 14,
                  borderRadius: 14,
                  background: 'rgba(255,255,255,0.06)',
                  border: '1px solid rgba(164,138,244,0.25)',
                }}
              >
                {diagramNodes.map((node, i) => {
                  const isStepActive = playingState === 'playing' && i === activeCaptionIndex % diagramNodes.length
                  return (
                    <React.Fragment key={i}>
                      <div
                        style={{
                          padding: '8px 14px',
                          borderRadius: 12,
                          background: isStepActive ? '#7956E8' : 'rgba(255,255,255,0.1)',
                          border: isStepActive ? '1px solid #FFF0B8' : '1px solid rgba(255,255,255,0.14)',
                          color: '#fff',
                          fontWeight: 800,
                          fontSize: '0.86rem',
                          transform: isStepActive ? 'scale(1.04)' : 'scale(1)',
                          transition: 'all 0.25s ease',
                        }}
                      >
                        <span style={{ opacity: 0.7, marginRight: 6 }}>{i + 1}.</span>
                        {node}
                      </div>
                      {i < diagramNodes.length - 1 && (
                        <span style={{ color: '#A48AF4', fontWeight: 900 }}>
                          {visualMedium === 'timeline_map' ? '───▶' : '→'}
                        </span>
                      )}
                    </React.Fragment>
                  )
                })}
              </div>
            )}

            {realWorldExample && (
              <div
                style={{
                  padding: '10px 14px',
                  borderRadius: 12,
                  background: 'rgba(221, 246, 233, 0.12)',
                  border: '1px solid rgba(221, 246, 233, 0.3)',
                  color: '#DDF6E9',
                  fontSize: '0.88rem',
                  fontWeight: 700,
                }}
              >
                Real-World Analogy: {realWorldExample}
              </div>
            )}

            {scene3d && !show3d && (
              <button
                type="button"
                className="btn btn-secondary"
                style={{ alignSelf: 'flex-start', minHeight: 34, fontSize: '0.8rem' }}
                onClick={() => onShow3dChange(true)}
              >
                Launch 3D Model ({scene3d.title})
              </button>
            )}
          </div>
        )}

        {/* Synchronized YouTube-style Captions */}
        {showCaptions && activeCaption && (
          <div
            style={{
              padding: '10px 14px',
              borderRadius: 12,
              background: 'rgba(12, 10, 22, 0.85)',
              border: '1px solid rgba(255,255,255,0.14)',
              color: '#F8F7FF',
              fontSize: '0.95rem',
              lineHeight: 1.55,
              textAlign: 'center',
            }}
          >
            {renderHighlightedCaption(activeCaption)}
          </div>
        )}
      </div>

      {/* Progress Scrubber Bar */}
      <div style={{ height: 5, background: 'rgba(255,255,255,0.12)', width: '100%' }}>
        <div
          style={{
            height: '100%',
            width: `${Math.min(100, Math.max(4, progressPct))}%`,
            background: 'linear-gradient(90deg, #7956E8, #A48AF4)',
            transition: 'width 0.3s ease',
          }}
        />
      </div>

      {/* YouTube-Style Transport Controls */}
      <div
        style={{
          padding: '10px 14px',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 10,
          background: '#1E1A33',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn btn-ghost"
            style={{ minHeight: 34, padding: '4px 9px', color: '#F8F7FF' }}
            disabled={!canPrev}
            onClick={onPrevScene}
            title="Previous scene"
          >
            <SkipBack size={16} />
          </button>

          <button
            type="button"
            className="btn btn-primary"
            style={{ minHeight: 36, padding: '4px 14px', fontSize: '0.84rem' }}
            onClick={onPlayPause}
            disabled={playingState === 'loading'}
          >
            {playingState === 'loading' ? (
              <Loader2 size={15} className="spin" />
            ) : playingState === 'playing' ? (
              <Pause size={15} />
            ) : (
              <Play size={15} />
            )}
            <span>
              {playingState === 'loading'
                ? 'Generating Audio...'
                : playingState === 'playing'
                ? 'Pause'
                : playingState === 'paused'
                ? 'Resume'
                : 'Play'}
            </span>
          </button>

          <button
            type="button"
            className="btn btn-ghost"
            style={{ minHeight: 34, padding: '4px 9px', color: '#F8F7FF' }}
            onClick={onReplay}
            disabled={playingState === 'loading'}
            title="Replay scene"
          >
            <RotateCcw size={15} />
          </button>

          <button
            type="button"
            className="btn btn-ghost"
            style={{ minHeight: 34, padding: '4px 9px', color: '#F8F7FF' }}
            disabled={!canNext}
            onClick={onNextScene}
            title="Next scene"
          >
            <SkipForward size={16} />
          </button>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {voiceOptions.length > 0 && onVoiceChange && (
            <select
              aria-label="Select narration voice"
              value={selectedVoiceId}
              onChange={(e) => onVoiceChange(e.target.value)}
              style={{
                background: '#2B2547',
                color: '#F8F7FF',
                border: '1px solid #443B70',
                borderRadius: 8,
                padding: '4px 8px',
                fontSize: '0.78rem',
              }}
            >
              {voiceOptions.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
          )}

          <select
            aria-label="Playback speed"
            value={String(playbackRate)}
            onChange={(e) => onPlaybackRateChange(Number(e.target.value))}
            style={{
              background: '#2B2547',
              color: '#F8F7FF',
              border: '1px solid #443B70',
              borderRadius: 8,
              padding: '4px 8px',
              fontSize: '0.78rem',
            }}
          >
            <option value="0.85">0.85x</option>
            <option value="1">1.0x</option>
            <option value="1.15">1.15x</option>
            <option value="1.25">1.25x</option>
          </select>

          <button
            type="button"
            className="btn btn-ghost"
            style={{ minHeight: 34, padding: '4px 9px', color: showCaptions ? '#FFF0B8' : '#A8A0C8' }}
            onClick={() => setShowCaptions((c) => !c)}
            title="Toggle captions"
          >
            <Captions size={16} />
          </button>

          <button
            type="button"
            className="btn btn-ghost"
            style={{ minHeight: 34, padding: '4px 9px', color: '#F8F7FF' }}
            onClick={toggleFullscreen}
            title={isFullscreen ? 'Exit fullscreen' : 'Fullscreen'}
          >
            {isFullscreen ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
          </button>
        </div>
      </div>

      {audioNotice && (
        <div
          style={{
            padding: '7px 14px',
            background: '#262040',
            color: '#FFF0B8',
            fontSize: '0.76rem',
            borderTop: '1px solid rgba(255,255,255,0.08)',
          }}
        >
          {audioNotice}
        </div>
      )}
    </div>
  )
}
