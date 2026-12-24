import type {
  AuthResponse,
  ChapterItem,
  ChapterJourney,
  ChapterOutline,
  ChatConversation,
  ChatMessage,
  ClassroomState,
  ClassroomVisualResponse,
  ConceptProgress,
  GradeInfo,
  HealthStatus,
  JourneyQuestion,
  JourneyQuizResult,
  KnowledgeSource,
  LearningSummary,
  LessonSession,
  LLMStatus,
  ResourceItem,
  SlideClassroomBundle,
  StudentChapterProgress,
  StudentProfile,
  SubjectWithBooks,
  VoiceStatus,
  VoiceSynthesizeResponse,
} from '../types/mimo'

export class MimoApiError extends Error {
  status: number
  code?: string
  retryable?: boolean
  constructor(message: string, status: number, code?: string, retryable?: boolean) {
    super(message)
    this.status = status
    this.code = code
    this.retryable = retryable
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new MimoApiError(data.error || `Request failed (${res.status})`, res.status, data.code, data.retryable)
  }
  return data as T
}

export const mimoApi = {
  health: () => request<HealthStatus>('/api/health'),
  getGrades: () => request<{ grades: GradeInfo[] }>('/api/grades'),
  getSubjects: (grade: string) =>
    request<{ grade: string; subjects: SubjectWithBooks[] }>(
      `/api/subjects?grade=${encodeURIComponent(grade)}`
    ),
  getChapters: (grade: string, subject: string, book?: string, q?: string) => {
    const params = new URLSearchParams({ grade, subject })
    if (book) params.set('book', book)
    if (q) params.set('q', q)
    return request<{ grade: string; subject: string; chapters: ChapterItem[] }>(
      `/api/chapters?${params.toString()}`
    )
  },
  getChapterDetail: (
    grade: string,
    subject: string,
    book: string,
    chapter: string,
    chapterNumber?: string
  ) => {
    const params = new URLSearchParams({ grade, subject, book, chapter })
    if (chapterNumber !== undefined) params.set('chapter_number', chapterNumber)
    return request<{ outline: ChapterOutline; resources: ResourceItem[] }>(
      `/api/chapter-detail?${params.toString()}`
    )
  },
  search: (q: string, grade?: string) => {
    const params = new URLSearchParams({ q })
    if (grade) params.set('grade', grade)
    return request<{
      results: Array<{
        grade: string
        subject: string
        book: string
        chapter: string
        chapter_number: string
      }>
    }>(`/api/search?${params.toString()}`)
  },
  getLearningSummary: () => request<LearningSummary>('/api/learning-summary'),
  updateProfile: (patch: Partial<StudentProfile>) =>
    request<{ profile: StudentProfile }>('/api/profile', {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  startOrResumeSession: (payload: {
    grade: string
    subject: string
    book: string
    chapter: string
    chapter_number?: string
    mode?: 'lesson' | 'revision'
  }) =>
    request<{ session: LessonSession; outline: ChapterOutline }>('/api/sessions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateSession: (
    id: number,
    patch: { status?: string; current_step_index?: number; total_steps?: number }
  ) =>
    request<{ session: LessonSession }>(`/api/sessions/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  getConversations: () => request<{ conversations: ChatConversation[] }>('/api/conversations'),
  getMessages: (convId: number) =>
    request<{ messages: ChatMessage[] }>(`/api/conversations/${convId}`),
  askMimo: (payload: {
    question: string
    conversation_id?: number | null
    session_id?: number | null
    preferred_language?: string
    grade?: string
    subject?: string
    book?: string
    chapter?: string
    concept_title?: string
    attachment_name?: string | null
    attachment_type?: string | null
  }) =>
    request<{
      conversation_id: number
      reply: string
      response_kind: string
      sources: KnowledgeSource[]
      preferred_language?: string
    }>('/api/ask', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getLlmStatus: () => request<LLMStatus>('/api/llm/status'),
  getClassroomState: (sessionId: number) =>
    request<ClassroomState>(`/api/classroom/state?session_id=${sessionId}`),
  generateClassroomOutline: (sessionId: number) =>
    request<ClassroomState>('/api/classroom/outline', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId }),
    }),
  submitConceptAnswer: (sessionId: number, conceptId: number, answer: string) =>
    request<{
      is_correct: boolean
      feedback: string
      suggest_simpler: boolean
      concept_progress: ConceptProgress
    }>('/api/classroom/answer', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId, concept_id: conceptId, answer }),
    }),
  requestConceptHint: (sessionId: number, conceptId: number) =>
    request<{ hint: string; concept_progress: ConceptProgress }>('/api/classroom/hint', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId, concept_id: conceptId }),
    }),
  requestSimplerExplanation: (sessionId: number, conceptId: number) =>
    request<{ simpler_explanation: string; simpler_example: string }>('/api/classroom/simpler', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId, concept_id: conceptId }),
    }),
  completeClassroomLesson: (sessionId: number) =>
    request<{
      session: LessonSession
      streak: { current_streak: number; best_streak: number }
      needs_revision: Array<{ title: string; attempts_count: number }>
    }>('/api/classroom/complete', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId }),
    }),
  getSlideClassroom: (sessionId: number) =>
    request<SlideClassroomBundle>(`/api/classroom/slides?session_id=${sessionId}`),
  generateSlideLesson: (sessionId: number) =>
    request<SlideClassroomBundle>('/api/classroom/slides/generate', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId }),
    }),
  advanceSlide: (payload: {
    session_id: number
    slide_index: number
    mark_completed_slide_id?: number
    narration_enabled?: number
  }) =>
    request<SlideClassroomBundle>('/api/classroom/slides/advance', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  submitSlideAnswer: (sessionId: number, slideId: number, answer: string) =>
    request<{
      is_correct: boolean
      feedback: string
      suggest_simpler: boolean
      completed_slides: number[]
    }>('/api/classroom/slides/answer', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId, slide_id: slideId, answer }),
    }),
  requestSlideHint: (sessionId: number, slideId: number) =>
    request<{ hint: string; hints_used: number }>('/api/classroom/slides/hint', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId, slide_id: slideId }),
    }),
  generateClassroomVisuals: (payload: {
    session_id?: number
    slide_id?: number
    canonical_chapter_id?: number
    grade?: string
    subject?: string
    book?: string
    chapter?: string
    topic?: string
    objective?: string
    explanation?: string
    language?: string
    custom_request?: string
    force_refresh?: boolean
  }) =>
    request<ClassroomVisualResponse>('/api/classroom/visuals', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  validateUpload: (name: string, size: number) =>
    request<{ valid: boolean; name: string; ext: string; size: number }>('/api/upload-validate', {
      method: 'POST',
      body: JSON.stringify({ name, size }),
    }),
  saveQuestion: (payload: {
    grade: string
    subject: string
    chapter: string
    question: string
    answer_summary: string
    source_reference?: string
  }) =>
    request<{ id: number }>('/api/saved-questions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  register: (payload: {
    email: string
    password: string
    name: string
    grade: string
    preferred_language?: string
  }) =>
    request<AuthResponse>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  logout: () =>
    request<{ ok: boolean }>('/api/auth/logout', {
      method: 'POST',
      body: JSON.stringify({}),
    }),
  getAuthMe: () =>
    request<{
      authenticated: boolean
      user_id: number | null
      student_id: number
      email: string | null
      role: string
      profile: StudentProfile | null
    }>('/api/auth/me'),
  getVoiceStatus: () => request<VoiceStatus>('/api/voice/status'),
  synthesizeVoice: (payload: {
    text: string
    language?: string
    voice_id?: string
    rate?: number
    lesson_version?: number
    is_personalized?: boolean
    session_id?: number
  }) =>
    request<VoiceSynthesizeResponse>('/api/voice/synthesize', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getChapterJourney: (sessionId: number) =>
    request<{ journey: ChapterJourney | null; progress: StudentChapterProgress | null }>(
      `/api/chapter-journey?session_id=${sessionId}`
    ),
  generateChapterJourney: (sessionId: number) =>
    request<{ journey: ChapterJourney; progress: StudentChapterProgress }>(
      '/api/chapter-journey/generate',
      {
        method: 'POST',
        body: JSON.stringify({ session_id: sessionId }),
      }
    ),
  updateJourneyStage: (payload: {
    session_id: number
    stage: StudentChapterProgress['current_stage']
    topic_index?: number
    completed_topic_index?: number
  }) =>
    request<{ progress: StudentChapterProgress }>('/api/chapter-journey/stage', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  submitJourneyQuiz: (payload: {
    session_id: number
    topic_index: number
    question: JourneyQuestion
    answer: string
    difficulty?: string
    is_final_assessment?: boolean
  }) =>
    request<JourneyQuizResult>('/api/chapter-journey/quiz', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}
