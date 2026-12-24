/** Modular Text-to-Speech engine with async voiceschanged detection, Hindi (hi-IN) support, and sentence cues. */

export interface TtsVoiceInfo {
  voiceURI: string
  name: string
  lang: string
}

export interface SpeakOptions {
  language: string
  rate: number
  pitch?: number
  voiceURI?: string | null
  onSentenceStart?: (index: number) => void
  onEnd?: () => void
  onError?: (message: string) => void
}

export function splitSentences(text: string): string[] {
  const cleaned = (text || '').trim()
  if (!cleaned) return []
  // Split on English or Devanagari sentence boundaries while preserving natural pauses
  return cleaned
    .split(/(?<=[.!?।])\s+/)
    .map((s) => s.trim())
    .filter(Boolean)
}

export function normalizeLangTag(lang: string): string {
  return (lang || '').replace(/_/g, '-').trim().toLowerCase()
}

export function isHindiVoice(voice: { lang: string; name?: string }): boolean {
  const tag = normalizeLangTag(voice.lang)
  const name = (voice.name || '').toLowerCase()
  return (
    tag === 'hi' ||
    tag === 'hi-in' ||
    tag.startsWith('hi-') ||
    tag === 'hin' ||
    name.includes('hindi') ||
    name.includes('हिन्दी')
  )
}

export function targetLangPrefix(language: string): string {
  const low = (language || 'English (India)').toLowerCase()
  if (low.includes('hindi') || low === 'hi' || low.includes('hinglish')) return 'hi'
  if (low.includes('bengali') || low === 'bn') return 'bn'
  if (low.includes('marathi') || low === 'mr') return 'mr'
  if (low.includes('tamil') || low === 'ta') return 'ta'
  if (low.includes('telugu') || low === 'te') return 'te'
  if (low.includes('kannada') || low === 'kn') return 'kn'
  if (low.includes('malayalam') || low === 'ml') return 'ml'
  if (low.includes('gujarati') || low === 'gu') return 'gu'
  if (low.includes('punjabi') || low === 'pa') return 'pa'
  if (low.includes('odia') || low === 'or') return 'or'
  if (low.includes('urdu') || low === 'ur') return 'ur'
  if (low === 'spanish') return 'es'
  if (low === 'french') return 'fr'
  return 'en'
}

export function voiceMatchesLanguage(voice: { lang: string; name?: string }, language: string): boolean {
  const prefix = targetLangPrefix(language)
  if (prefix === 'hi') return isHindiVoice(voice)
  const tag = normalizeLangTag(voice.lang)
  return tag === prefix || tag.startsWith(`${prefix}-`)
}

class BrowserSpeechSynthesisEngine {
  private cancelled = false
  private paused = false
  private runToken = 0
  private activeAudio: HTMLAudioElement | null = null
  private currentRate = 1.0

  isSupported(): boolean {
    return typeof window !== 'undefined' && 'speechSynthesis' in window
  }

  getAllVoices(): TtsVoiceInfo[] {
    if (!this.isSupported()) return []
    const all = window.speechSynthesis.getVoices() || []
    return all.map((v) => ({
      voiceURI: v.voiceURI,
      name: v.name,
      lang: v.lang,
    }))
  }

  getVoices(language?: string): TtsVoiceInfo[] {
    const mapped = this.getAllVoices()
    if (!language) return mapped
    return mapped.filter((v) => voiceMatchesLanguage(v, language))
  }

  subscribeVoices(cb: (voices: TtsVoiceInfo[]) => void): () => void {
    cb(this.getAllVoices())
    if (!this.isSupported()) return () => {}
    const handler = () => cb(this.getAllVoices())
    const synth = window.speechSynthesis
    if (typeof synth.addEventListener === 'function') {
      synth.addEventListener('voiceschanged', handler)
      return () => synth.removeEventListener('voiceschanged', handler)
    }
    const prev = synth.onvoiceschanged
    synth.onvoiceschanged = handler
    return () => {
      if (synth.onvoiceschanged === handler) {
        synth.onvoiceschanged = prev || null
      }
    }
  }

  pickBestVoice(language: string, preferredVoiceURI?: string | null): SpeechSynthesisVoice | null {
    if (!this.isSupported()) return null
    const rawVoices = window.speechSynthesis.getVoices() || []
    const matching = rawVoices.filter((v) => voiceMatchesLanguage(v, language))
    if (matching.length === 0) return null

    if (preferredVoiceURI) {
      const exact = matching.find((v) => v.voiceURI === preferredVoiceURI || v.name === preferredVoiceURI)
      if (exact) return exact
    }

    const prefix = targetLangPrefix(language)
    const exactRegion = matching.find((v) => normalizeLangTag(v.lang) === `${prefix}-in`)
    return exactRegion || matching[0]
  }

  speak(text: string, opts: SpeakOptions): void {
    if (!this.isSupported()) {
      opts.onError?.('Browser SpeechSynthesis is not supported on this device.')
      return
    }
    const sentences = splitSentences(text)
    if (sentences.length === 0) {
      opts.onEnd?.()
      return
    }

    this.stop()
    const myRun = ++this.runToken
    this.cancelled = false
    this.paused = false

    const prefix = targetLangPrefix(opts.language)
    const chosenVoice = this.pickBestVoice(opts.language, opts.voiceURI)

    // Never silently switch Hindi or another non-English language to an English voice
    if (prefix !== 'en' && !chosenVoice) {
      opts.onError?.(
        `No ${opts.language} voice is detected in Chrome/Windows. Install Hindi (India) in Windows Settings -> Time & language -> Speech, then refresh Chrome.`
      )
      return
    }

    let idx = 0
    const speakNext = () => {
      if (this.cancelled || this.runToken !== myRun || idx >= sentences.length) {
        if (!this.cancelled && this.runToken === myRun) opts.onEnd?.()
        return
      }
      const currentIdx = idx
      opts.onSentenceStart?.(currentIdx)
      const utt = new SpeechSynthesisUtterance(sentences[currentIdx])
      utt.rate = Math.min(1.5, Math.max(0.7, opts.rate || 1.0))
      utt.pitch = opts.pitch ?? 1.0
      utt.lang = prefix === 'en' ? 'en-IN' : `${prefix}-IN`
      if (chosenVoice) utt.voice = chosenVoice

      utt.onend = () => {
        if (this.cancelled || this.runToken !== myRun) return
        idx += 1
        speakNext()
      }
      utt.onerror = (e) => {
        if (this.cancelled || this.runToken !== myRun) return
        if (e.error === 'interrupted' || e.error === 'canceled') return
        opts.onError?.(`Narration playback error (${e.error}).`)
      }
      window.speechSynthesis.speak(utt)
    }

    speakNext()
  }

  testVoice(language: string, voiceURI?: string | null, rate = 1.0): Promise<{ ok: boolean; voiceName: string; message: string }> {
    return new Promise((resolve) => {
      const prefix = targetLangPrefix(language)
      const sample =
        prefix === 'hi'
          ? 'नमस्ते! मैं मीमो हूँ। आज हम मिलकर एक नया विषय सीखेंगे।'
          : 'Hello! I am Mimo, ready to learn together.'
      const best = this.pickBestVoice(language, voiceURI)
      this.speak(sample, {
        language,
        rate,
        voiceURI,
        onEnd: () =>
          resolve({
            ok: true,
            voiceName: best?.name || 'System Default',
            message: `Played ${language} sample using ${best?.name || 'System Default'}.`,
          }),
        onError: (err) =>
          resolve({
            ok: false,
            voiceName: best?.name || 'None',
            message: err,
          }),
      })
    })
  }

  playCloudAudio(
    chunks: Array<{ chunk_index: number; text: string; audio_base64?: string }>,
    fallbackAudioBase64: string,
    mimeType: string,
    opts: SpeakOptions,
  ): void {
    this.stop()
    const myRun = ++this.runToken
    this.cancelled = false
    this.paused = false
    this.currentRate = Math.min(1.5, Math.max(0.7, opts.rate || 1.0))

    const playableChunks = chunks.filter((c) => Boolean(c.audio_base64))
    if (playableChunks.length === 0 && !fallbackAudioBase64) {
      opts.onError?.('No audio data returned by cloud TTS.')
      return
    }

    if (playableChunks.length === 0) {
      const audio = new Audio(`data:${mimeType || 'audio/wav'};base64,${fallbackAudioBase64}`)
      audio.playbackRate = this.currentRate
      this.activeAudio = audio
      opts.onSentenceStart?.(0)
      audio.onended = () => {
        if (this.cancelled || this.runToken !== myRun) return
        this.activeAudio = null
        opts.onEnd?.()
      }
      audio.onerror = () => {
        if (this.cancelled || this.runToken !== myRun) return
        this.activeAudio = null
        opts.onError?.('Cloud audio playback failed.')
      }
      audio.play().catch((err) => {
        if (this.cancelled || this.runToken !== myRun) return
        opts.onError?.(err?.message || 'Browser blocked audio playback.')
      })
      return
    }

    let idx = 0
    const playNext = () => {
      if (this.cancelled || this.runToken !== myRun || idx >= playableChunks.length) {
        if (!this.cancelled && this.runToken === myRun) {
          this.activeAudio = null
          opts.onEnd?.()
        }
        return
      }
      const ch = playableChunks[idx]
      opts.onSentenceStart?.(idx)
      const audio = new Audio(`data:${mimeType || 'audio/wav'};base64,${ch.audio_base64}`)
      audio.playbackRate = this.currentRate
      this.activeAudio = audio
      audio.onended = () => {
        if (this.cancelled || this.runToken !== myRun) return
        idx += 1
        playNext()
      }
      audio.onerror = () => {
        if (this.cancelled || this.runToken !== myRun) return
        this.activeAudio = null
        opts.onError?.('Cloud audio chunk playback failed.')
      }
      audio.play().catch((err) => {
        if (this.cancelled || this.runToken !== myRun) return
        opts.onError?.(err?.message || 'Browser blocked audio playback.')
      })
    }

    playNext()
  }

  setRate(rate: number): void {
    this.currentRate = Math.min(1.5, Math.max(0.7, rate || 1.0))
    if (this.activeAudio) {
      this.activeAudio.playbackRate = this.currentRate
    }
  }

  pause(): void {
    this.paused = true
    if (this.activeAudio) {
      this.activeAudio.pause()
      return
    }
    if (!this.isSupported()) return
    window.speechSynthesis.pause()
  }

  resume(): void {
    this.paused = false
    if (this.activeAudio) {
      this.activeAudio.play().catch(() => {})
      return
    }
    if (!this.isSupported()) return
    window.speechSynthesis.resume()
  }

  stop(): void {
    this.cancelled = true
    this.paused = false
    this.runToken += 1
    if (this.activeAudio) {
      try {
        this.activeAudio.pause()
        this.activeAudio.src = ''
      } catch {}
      this.activeAudio = null
    }
    if (this.isSupported()) {
      window.speechSynthesis.cancel()
    }
  }

  isPaused(): boolean {
    return this.paused
  }
}

export const ttsEngine = new BrowserSpeechSynthesisEngine()
