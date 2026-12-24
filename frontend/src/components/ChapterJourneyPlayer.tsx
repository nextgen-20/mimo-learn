import React, { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Award,
  BookOpen,
  CheckCircle2,
} from 'lucide-react'
import { mimoApi } from '../api/client'
import { splitSentences, ttsEngine } from '../tts/ttsEngine'
import type {
  ChapterJourney,
  JourneyQuestion,
  JourneyQuizResult,
  MascotMood,
  StudentChapterProgress,
  VoiceStatus,
} from '../types/mimo'
import { DocumentaryStage } from './DocumentaryStage'
import { MimoMascot } from './MimoMascot'

interface ChapterJourneyPlayerProps {
  sessionId: number
  chapterTitle: string
  language: string
  voiceURI?: string
  speechRate?: number
  onMascotMoodChange?: (mood: MascotMood) => void
  onCompleted?: () => void
}

const MEDIUM_LABELS: Record<string, string> = {
  '3d_animation': '3D Animated Segment',
  '3d_model': '3D Interactive Model',
  '2d_diagram': '2D Labelled Diagram',
  timeline_map: 'Timeline & Milestones',
  chart_graph: 'Chart & Comparison',
  whiteboard_steps: 'Step-by-Step Whiteboard',
  text_example: 'Concept & Real-World Example',
}

export const ChapterJourneyPlayer: React.FC<ChapterJourneyPlayerProps> = ({
  sessionId,
  chapterTitle,
  language,
  voiceURI,
  speechRate = 1.0,
  onMascotMoodChange,
  onCompleted,
}) => {
  const [journey, setJourney] = useState<ChapterJourney | null>(null)
  const [progress, setProgress] = useState<StudentChapterProgress | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [conceptIndex, setConceptIndex] = useState(0)
  const [quizIndex, setQuizIndex] = useState(0)
  const [assessIndex, setAssessIndex] = useState(0)
  const [show3DSegment, setShow3DSegment] = useState(false)

  const [playingAudio, setPlayingAudio] = useState<'idle' | 'loading' | 'playing' | 'paused'>('idle')
  const [activeCaptionIdx, setActiveCaptionIdx] = useState<number>(0)
  const [mascotMood, setMascotMood] = useState<MascotMood>('teaching')
  const [playbackRate, setPlaybackRate] = useState<number>(speechRate)
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus | null>(null)
  const [selectedCloudVoice, setSelectedCloudVoice] = useState<string>('vaidehi')
  const [audioProviderLabel, setAudioProviderLabel] = useState<string>('')
  const [audioNotice, setAudioNotice] = useState<string | null>(null)
  const audioMemCacheRef = useRef<Record<string, { chunks: Array<{ chunk_index: number; text: string; audio_base64?: string }>; audio_base64: string; mime_type: string; provider: string }>>({})
  const audioReqIdRef = useRef(0)

  const [answerInput, setAnswerInput] = useState('')
  const [matchSelections, setMatchSelections] = useState<Record<string, string>>({})
  const [submitting, setSubmitting] = useState(false)
  const [quizFeedback, setQuizFeedback] = useState<JourneyQuizResult | null>(null)
  const [difficulty, setDifficulty] = useState<'easy' | 'medium' | 'hard'>('medium')

  const updateMood = (m: MascotMood) => {
    setMascotMood(m)
    onMascotMoodChange?.(m)
  }

  useEffect(() => {
    mimoApi.getVoiceStatus().then(setVoiceStatus).catch(() => {})
  }, [])

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    mimoApi
      .getChapterJourney(sessionId)
      .then(async (res) => {
        if (!active) return
        if (res.journey && res.progress) {
          setJourney(res.journey)
          setProgress(res.progress)
          return
        }
        const gen = await mimoApi.generateChapterJourney(sessionId)
        if (!active) return
        setJourney(gen.journey)
        setProgress(gen.progress)
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Could not load chapter journey.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
      ttsEngine.stop()
    }
  }, [sessionId])

  const stage = progress?.current_stage || 'intro'
  const topicIdx = progress?.current_topic_index || 0
  const topics = journey?.topics || []
  const currentTopic = topics[topicIdx] || topics[0] || null
  const concepts = currentTopic?.concepts || []
  const currentConcept = concepts[conceptIndex] || concepts[0] || null

  // Automatically show 3D segment only for concepts whose selected medium uses 3D
  useEffect(() => {
    setShow3DSegment(Boolean(currentConcept?.scene_3d))
    setActiveCaptionIdx(0)
    setQuizFeedback(null)
    setAnswerInput('')
    setMatchSelections({})
    audioReqIdRef.current += 1
    ttsEngine.stop()
    setPlayingAudio('idle')
    setAudioNotice(null)
  }, [stage, topicIdx, conceptIndex, quizIndex, assessIndex])

  const persistStage = async (
    nextStage: StudentChapterProgress['current_stage'],
    nextTopicIdx = topicIdx,
    completedTopicIdx?: number,
  ) => {
    const res = await mimoApi.updateJourneyStage({
      session_id: sessionId,
      stage: nextStage,
      topic_index: nextTopicIdx,
      completed_topic_index: completedTopicIdx,
    })
    setProgress(res.progress)
  }

  const speakText = async (text: string) => {
    const clean = (text || '').trim()
    if (!clean) return
    const reqId = ++audioReqIdRef.current
    ttsEngine.stop()
    setAudioNotice(null)
    setPlayingAudio('loading')
    updateMood('explaining')

    const cacheKey = `${language}|${selectedCloudVoice}|${playbackRate.toFixed(2)}|${clean}`
    const cached = audioMemCacheRef.current[cacheKey]
    const playFromCloud = (payload: {
      chunks: Array<{ chunk_index: number; text: string; audio_base64?: string }>
      audio_base64: string
      mime_type: string
      provider: string
    }) => {
      if (audioReqIdRef.current !== reqId) return
      setPlayingAudio('playing')
      setAudioProviderLabel(
        payload.provider === 'mithi_v2_flash' ? 'Mithi V2 Flash (Cloud TTS)' : payload.provider,
      )
      ttsEngine.playCloudAudio(payload.chunks, payload.audio_base64, payload.mime_type, {
        language,
        rate: playbackRate,
        onSentenceStart: (idx) => setActiveCaptionIdx(idx),
        onEnd: () => {
          setPlayingAudio('idle')
          updateMood('teaching')
        },
        onError: (msg) => {
          setPlayingAudio('idle')
          setAudioNotice(msg)
          updateMood('teaching')
        },
      })
    }

    if (cached) {
      playFromCloud(cached)
      return
    }

    try {
      const res = await mimoApi.synthesizeVoice({
        text: clean,
        language,
        voice_id: selectedCloudVoice,
        rate: playbackRate,
        lesson_version: journey?.journey_version || 1,
        session_id: sessionId,
      })
      if (audioReqIdRef.current !== reqId) return

      if (!res.fallback_to_browser && (res.audio_base64 || res.chunks?.some((c) => c.audio_base64))) {
        const entry = {
          chunks: res.chunks || [],
          audio_base64: res.audio_base64 || '',
          mime_type: res.mime_type || 'audio/wav',
          provider: res.provider,
        }
        audioMemCacheRef.current[cacheKey] = entry
        playFromCloud(entry)
        return
      }

      if (res.unsupported_language) {
        setPlayingAudio('idle')
        setAudioProviderLabel('Text Mode')
        setAudioNotice(res.fallback_message || 'Voice narration is unavailable for this language.')
        updateMood('teaching')
        return
      }

      // Cloud unavailable -> try browser SpeechSynthesis fallback honestly
      setAudioProviderLabel('Browser Speech Fallback')
      if (res.fallback_message) setAudioNotice(res.fallback_message)
    } catch {
      if (audioReqIdRef.current !== reqId) return
      setAudioProviderLabel('Browser Speech Fallback')
      setAudioNotice('Cloud speech service unavailable; trying browser voice.')
    }

    setPlayingAudio('playing')
    ttsEngine.speak(clean, {
      language,
      rate: playbackRate,
      voiceURI: voiceURI || undefined,
      onSentenceStart: (idx) => setActiveCaptionIdx(idx),
      onEnd: () => {
        setPlayingAudio('idle')
        updateMood('teaching')
      },
      onError: (msg) => {
        setPlayingAudio('idle')
        setAudioNotice(msg)
        updateMood('teaching')
      },
    })
  }

  const togglePlayPause = (text: string) => {
    if (playingAudio === 'loading') return
    if (playingAudio === 'playing') {
      ttsEngine.pause()
      setPlayingAudio('paused')
    } else if (playingAudio === 'paused') {
      ttsEngine.resume()
      setPlayingAudio('playing')
    } else {
      void speakText(text)
    }
  }

  const submitQuestion = async (q: JourneyQuestion, isFinal: boolean) => {
    const payloadAns =
      q.question_type === 'match' ? JSON.stringify(matchSelections) : answerInput.trim()
    if (!payloadAns || submitting) return
    setSubmitting(true)
    updateMood('thinking')
    try {
      const res = await mimoApi.submitJourneyQuiz({
        session_id: sessionId,
        topic_index: q.topic_index ?? topicIdx,
        question: q,
        answer: payloadAns,
        difficulty,
        is_final_assessment: isFinal,
      })
      setQuizFeedback(res)
      updateMood(res.mascot_mood)
      setDifficulty((res.next_difficulty as 'easy' | 'medium' | 'hard') || 'medium')
      if (progress) {
        setProgress({
          ...progress,
          topic_scores: res.topic_scores,
          weak_topics: res.weak_topics,
          ...(isFinal ? { assessment_completed: 1, current_stage: 'completed' } : {}),
        })
      }
      if (isFinal) {
        onCompleted?.()
      }
    } finally {
      setSubmitting(false)
    }
  }

  if (loading) {
    return (
      <div className="card" style={{ padding: 24, display: 'flex', alignItems: 'center', gap: 14 }}>
        <MimoMascot mood="thinking" size={56} showMoodLabel />
        <div>
          <div style={{ fontWeight: 800 }}>Preparing Chapter-Wise Visual Journey...</div>
          <div className="muted" style={{ fontSize: '0.84rem' }}>
            Structuring introduction, topics, visual mediums, and checks for {chapterTitle}.
          </div>
        </div>
      </div>
    )
  }

  if (error || !journey || !progress) {
    return (
      <div className="card" style={{ padding: 20, background: 'var(--surface-warn)', borderColor: 'rgba(245, 158, 11, 0.4)' }}>
        <strong>Chapter Journey unavailable:</strong> {error || 'Could not load chapter plan.'}
      </div>
    )
  }

  const renderQuestionBox = (q: JourneyQuestion, isFinal: boolean, onNext: () => void) => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12, padding: 16, borderRadius: 12, background: 'var(--surface-sub)', border: '1px solid var(--border)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
        <span className="badge badge-purple">{q.question_type.replace('_', ' ').toUpperCase()}</span>
        <span className="badge badge-blue">Difficulty: {difficulty}</span>
      </div>
      <div style={{ fontWeight: 800, fontSize: '1rem' }}>{q.prompt}</div>

      {(q.question_type === 'mcq' || q.question_type === 'true_false') && q.options && (
        <div style={{ display: 'grid', gap: 8 }}>
          {q.options.map((opt) => (
            <button
              key={opt}
              type="button"
              className={`btn ${answerInput === opt ? 'btn-primary' : 'btn-secondary'}`}
              style={{ justifyContent: 'flex-start', textAlign: 'left' }}
              onClick={() => setAnswerInput(opt)}
            >
              {opt}
            </button>
          ))}
        </div>
      )}

      {q.question_type === 'match' && q.pairs && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {Object.keys(q.pairs).map((leftKey) => {
            const rightOpts = Object.values(q.pairs || {})
            return (
              <div key={leftKey} style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
                <span style={{ fontWeight: 700, minWidth: 140 }}>{leftKey}</span>
                <select
                  className="select"
                  style={{ flex: 1, minWidth: 160 }}
                  value={matchSelections[leftKey] || ''}
                  onChange={(e) => setMatchSelections((p) => ({ ...p, [leftKey]: e.target.value }))}
                >
                  <option value="">Select match...</option>
                  {rightOpts.map((rv) => (
                    <option key={rv} value={rv}>{rv}</option>
                  ))}
                </select>
              </div>
            )
          })}
        </div>
      )}

      {(q.question_type === 'short_answer' || q.question_type === 'application') && (
        <textarea
          className="input"
          rows={3}
          placeholder="Write your explanation here..."
          value={answerInput}
          onChange={(e) => setAnswerInput(e.target.value)}
        />
      )}

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
        <button
          type="button"
          className="btn btn-primary"
          disabled={submitting || (q.question_type === 'match' ? Object.keys(matchSelections).length === 0 : !answerInput.trim())}
          onClick={() => submitQuestion(q, isFinal)}
        >
          {submitting ? 'Checking...' : 'Check Answer'}
        </button>
        {quizFeedback && (
          <button type="button" className="btn btn-secondary" onClick={onNext}>
            Continue <ArrowRight size={15} />
          </button>
        )}
      </div>

      {quizFeedback && (
        <div
          style={{
            padding: 12,
            borderRadius: 12,
            background: quizFeedback.is_correct ? 'var(--mint)' : 'var(--surface-error)',
            color: quizFeedback.is_correct ? '#6EE7B7' : '#FDA4AF',
            fontWeight: 700,
          }}
        >
          {quizFeedback.feedback}
        </div>
      )}
    </div>
  )

  const langVoices =
    voiceStatus?.languages?.[language]?.voices ||
    voiceStatus?.languages?.['Hindi']?.voices ||
    []

  const stageProgressPct =
    stage === 'intro'
      ? 10
      : stage === 'topic'
      ? 15 + Math.round(((topicIdx + (conceptIndex + 1) / Math.max(1, concepts.length)) / Math.max(1, topics.length)) * 55)
      : stage === 'topic_quiz'
      ? 75
      : stage === 'revision'
      ? 88
      : 100

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Chapter Journey Stage Stepper */}
      <div className="card" style={{ padding: '12px 16px', display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <MimoMascot mood={mascotMood} size={46} showMoodLabel />
          <div>
            <div style={{ fontWeight: 900, fontSize: '0.94rem' }}>{chapterTitle}</div>
            <div className="muted" style={{ fontSize: '0.76rem' }}>
              Topic {Math.min(topicIdx + 1, Math.max(1, topics.length))} of {topics.length} · Stage: {stage.replace('_', ' ')}
            </div>
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {(
            [
              ['intro', '1. Intro'],
              ['topic', '2. Topics'],
              ['topic_quiz', '3. Quiz'],
              ['revision', '4. Revision'],
              ['assessment', '5. Assessment'],
            ] as const
          ).map(([stKey, label]) => (
            <button
              key={stKey}
              type="button"
              className={`btn ${stage === stKey || (stage === 'completed' && stKey === 'assessment') ? 'btn-primary' : 'btn-ghost'}`}
              style={{ minHeight: 30, padding: '3px 10px', fontSize: '0.76rem' }}
              onClick={() => persistStage(stKey, topicIdx)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* STAGE 1: YOUTUBE-STYLE CHAPTER INTRODUCTION */}
      {stage === 'intro' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <DocumentaryStage
            title={chapterTitle}
            subtitle="Chapter Introduction"
            badgeLabel="Episode Intro"
            visualMedium="text_example"
            openingHook={journey.intro.why_learn}
            captions={splitSentences(journey.intro.narration || journey.intro.what_about)}
            highlightedTerms={journey.intro.outcomes || []}
            realWorldExample={journey.intro.real_world_connection}
            diagramNodes={journey.intro.outcomes || []}
            show3d={false}
            onShow3dChange={() => {}}
            activeCaptionIndex={activeCaptionIdx}
            playingState={playingAudio}
            audioProviderLabel={audioProviderLabel || (voiceStatus?.mithi_configured ? 'Mithi V2 Flash Ready' : 'Voice Ready')}
            audioNotice={audioNotice}
            playbackRate={playbackRate}
            onPlaybackRateChange={(r) => {
              setPlaybackRate(r)
              ttsEngine.setRate(r)
            }}
            onPlayPause={() => togglePlayPause(journey.intro.narration || journey.intro.what_about)}
            onReplay={() => void speakText(journey.intro.narration || journey.intro.what_about)}
            canPrev={false}
            canNext
            onNextScene={() => {
              setConceptIndex(0)
              persistStage('topic', 0)
            }}
            progressPct={stageProgressPct}
            voiceOptions={langVoices}
            selectedVoiceId={selectedCloudVoice}
            onVoiceChange={setSelectedCloudVoice}
          />
          <button
            type="button"
            className="btn btn-primary"
            style={{ alignSelf: 'flex-start' }}
            onClick={() => {
              setConceptIndex(0)
              persistStage('topic', 0)
            }}
          >
            Start Topic 1 <ArrowRight size={16} />
          </button>
        </div>
      )}

      {/* STAGE 2: YOUTUBE-STYLE DOCUMENTARY TOPIC TEACHING */}
      {stage === 'topic' && currentTopic && currentConcept && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <DocumentaryStage
            title={`${conceptIndex + 1}/${concepts.length} · ${currentConcept.title}`}
            subtitle={`Topic ${topicIdx + 1}: ${currentTopic.title}`}
            badgeLabel={MEDIUM_LABELS[currentConcept.visual_medium] || currentConcept.visual_medium}
            visualMedium={currentConcept.visual_medium}
            openingHook={conceptIndex === 0 ? currentTopic.opening_question : undefined}
            captions={
              currentConcept.narration_segments?.length
                ? currentConcept.narration_segments.map((s) => s.caption)
                : splitSentences(`${currentConcept.explanation} ${currentConcept.real_world_example || ''}`)
            }
            highlightedTerms={
              currentConcept.narration_segments?.flatMap((s) => s.highlighted_terms || []) || [currentConcept.title]
            }
            realWorldExample={currentConcept.real_world_example}
            diagramNodes={currentConcept.diagram_nodes || []}
            scene3d={currentConcept.scene_3d}
            show3d={show3DSegment}
            onShow3dChange={setShow3DSegment}
            activeCaptionIndex={activeCaptionIdx}
            playingState={playingAudio}
            audioProviderLabel={audioProviderLabel || (voiceStatus?.mithi_configured ? 'Mithi V2 Flash Ready' : 'Voice Ready')}
            audioNotice={audioNotice}
            playbackRate={playbackRate}
            onPlaybackRateChange={(r) => {
              setPlaybackRate(r)
              ttsEngine.setRate(r)
            }}
            onPlayPause={() =>
              togglePlayPause(`${currentConcept.explanation} ${currentConcept.real_world_example || ''}`)
            }
            onReplay={() =>
              void speakText(`${currentConcept.explanation} ${currentConcept.real_world_example || ''}`)
            }
            canPrev={conceptIndex > 0}
            onPrevScene={() => setConceptIndex((c) => Math.max(0, c - 1))}
            canNext
            onNextScene={() => {
              if (conceptIndex + 1 < concepts.length) {
                setConceptIndex(conceptIndex + 1)
              } else {
                setQuizIndex(0)
                persistStage('topic_quiz', topicIdx)
              }
            }}
            progressPct={stageProgressPct}
            voiceOptions={langVoices}
            selectedVoiceId={selectedCloudVoice}
            onVoiceChange={setSelectedCloudVoice}
          />

          {/* Concept Understanding Check */}
          {currentConcept.understanding_check?.prompt &&
            renderQuestionBox(
              {
                topic_index: topicIdx,
                question_type: 'short_answer',
                prompt: `Quick Check: ${currentConcept.understanding_check.prompt}`,
                expected_points: currentConcept.understanding_check.expected_points,
                difficulty,
              },
              false,
              () => {
                if (conceptIndex + 1 < concepts.length) {
                  setConceptIndex(conceptIndex + 1)
                } else {
                  setQuizIndex(0)
                  persistStage('topic_quiz', topicIdx)
                }
              },
            )}

          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={conceptIndex === 0}
              onClick={() => setConceptIndex((c) => Math.max(0, c - 1))}
            >
              <ArrowLeft size={15} /> Prev Concept
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                if (conceptIndex + 1 < concepts.length) {
                  setConceptIndex(conceptIndex + 1)
                } else {
                  setQuizIndex(0)
                  persistStage('topic_quiz', topicIdx)
                }
              }}
            >
              {conceptIndex + 1 < concepts.length ? 'Next Concept' : 'Start Topic Quiz'} <ArrowRight size={15} />
            </button>
          </div>
        </div>
      )}

      {/* STAGE 3: TOPIC QUIZ */}
      {stage === 'topic_quiz' && currentTopic && (
        <div className="whiteboard" style={{ gap: 14 }}>
          <span className="badge badge-pink" style={{ alignSelf: 'flex-start' }}>
            Topic {topicIdx + 1} Quiz · {currentTopic.title}
          </span>
          {currentTopic.quiz?.[quizIndex] ? (
            renderQuestionBox(currentTopic.quiz[quizIndex], false, () => {
              if (quizIndex + 1 < (currentTopic.quiz?.length || 0)) {
                setQuizIndex(quizIndex + 1)
                setQuizFeedback(null)
                setAnswerInput('')
              } else if (topicIdx + 1 < topics.length) {
                setConceptIndex(0)
                setQuizIndex(0)
                persistStage('topic', topicIdx + 1, topicIdx)
              } else {
                persistStage('revision', topicIdx, topicIdx)
              }
            })
          ) : (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                if (topicIdx + 1 < topics.length) {
                  setConceptIndex(0)
                  persistStage('topic', topicIdx + 1, topicIdx)
                } else {
                  persistStage('revision', topicIdx, topicIdx)
                }
              }}
            >
              {topicIdx + 1 < topics.length ? 'Next Topic' : 'Go to Chapter Revision'} <ArrowRight size={15} />
            </button>
          )}
        </div>
      )}

      {/* STAGE 4: CHAPTER REVISION */}
      {stage === 'revision' && (
        <div className="whiteboard" style={{ gap: 14 }}>
          <span className="badge badge-mint" style={{ alignSelf: 'flex-start' }}>
            <BookOpen size={13} /> Chapter Revision
          </span>
          <h3 style={{ margin: 0, fontWeight: 900 }}>Key Concepts & Summary</h3>
          <p style={{ margin: 0 }}>{journey.revision.summary}</p>
          {journey.revision.key_definitions?.length > 0 && (
            <ul>
              {journey.revision.key_definitions.map((d, i) => <li key={i}>{d}</li>)}
            </ul>
          )}
          {progress.weak_topics.length > 0 && (
            <div style={{ padding: 12, borderRadius: 12, background: '#FFF0B8', color: '#78350F', fontWeight: 700 }}>
              Recommended to revisit:{' '}
              {progress.weak_topics.map((wt) => topics[wt]?.title || `Topic ${wt + 1}`).join(', ')}
            </div>
          )}
          <button
            type="button"
            className="btn btn-primary"
            style={{ alignSelf: 'flex-start' }}
            onClick={() => {
              setAssessIndex(0)
              persistStage('assessment', topicIdx)
            }}
          >
            Start Final Chapter Assessment <ArrowRight size={15} />
          </button>
        </div>
      )}

      {/* STAGE 5: FINAL ASSESSMENT & COMPLETION */}
      {(stage === 'assessment' || stage === 'completed') && (
        <div className="whiteboard" style={{ gap: 14 }}>
          <span className="badge badge-purple" style={{ alignSelf: 'flex-start' }}>
            <Award size={13} /> Final Chapter Assessment
          </span>
          {stage === 'completed' ? (
            <div style={{ padding: 16, borderRadius: 16, background: 'var(--mint)', color: '#176B45', display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 900, fontSize: '1.05rem' }}>
                <CheckCircle2 size={22} /> Chapter Complete! Assessment Score: {progress.assessment_score ?? 100}%
              </div>
              {Object.entries(progress.topic_scores).length > 0 && (
                <div style={{ fontSize: '0.88rem' }}>
                  <strong>Performance by Topic:</strong>
                  <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                    {Object.entries(progress.topic_scores).map(([k, v]) => (
                      <li key={k}>
                        {topics[Number(k)]?.title || `Topic ${Number(k) + 1}`}: {v.correct}/{v.total} correct
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <button
                type="button"
                className="btn btn-secondary"
                style={{ alignSelf: 'flex-start' }}
                onClick={() => {
                  setConceptIndex(0)
                  persistStage('intro', 0)
                }}
              >
                Revisit Chapter from Start
              </button>
            </div>
          ) : journey.assessment?.[assessIndex] ? (
            renderQuestionBox(
              journey.assessment[assessIndex],
              assessIndex + 1 >= journey.assessment.length,
              () => {
                if (assessIndex + 1 < journey.assessment.length) {
                  setAssessIndex(assessIndex + 1)
                  setQuizFeedback(null)
                  setAnswerInput('')
                } else {
                  persistStage('completed', topicIdx)
                }
              },
            )
          ) : (
            <button type="button" className="btn btn-primary" onClick={() => persistStage('completed', topicIdx)}>
              Finish Chapter
            </button>
          )}
        </div>
      )}
    </div>
  )
}
