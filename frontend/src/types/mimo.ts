export type NavTab =
  | 'home'
  | 'explore'
  | 'ask'
  | 'classroom'
  | 'learning'
  | 'rewards'
  | 'profile'

export type MascotMood =
  | 'teaching'
  | 'listening'
  | 'thinking'
  | 'encouraging'
  | 'celebrating'
  | 'explaining'

export interface HealthStatus {
  ok: boolean
  canonical_chapters: number
  resources: number
  extracted_knowledge: number
  curriculum_content_extracted: boolean
}

export interface GradeInfo {
  id: number
  name: string
  sort_order: number
  subject_count: number
  chapter_count: number
}

export interface BookSummary {
  book: string
  canonical_chapter_count: number
}

export interface SubjectWithBooks {
  subject: string
  books: BookSummary[]
}

export interface ChapterItem {
  canonical_chapter_id: number
  book: string
  chapter_name: string
  chapter_number: string
  source_row_count: number
  resource_count: number
  session_status: 'not_started' | 'in_progress' | 'paused' | 'completed'
  progress_percent: number
}

export interface ResourceItem {
  id: number
  resource_type: string
  label: string
  raw_value: string | null
  classification: string
  platform: string
  url_reuse_status: string
  processing_status:
    | 'Pending'
    | 'Accessible'
    | 'Processing'
    | 'Processed'
    | 'Failed'
    | 'Restricted'
    | 'Unsupported'
    | 'Permission required'
  source_reference: string
}

export interface OutlineKnowledgeItem {
  title: string
  content: string
  page_or_timestamp_ref: string | null
  source_reference: string
}

export interface ChapterOutline {
  chapter: {
    id: number
    chapter_name: string
    chapter_number: string
    source_row_count: number
    grade: string
    subject: string
    book: string
  }
  resource_status_summary: Record<string, number>
  source_derived_outline: Record<string, OutlineKnowledgeItem[]>
  ai_supplementary_outline: Record<string, OutlineKnowledgeItem[]>
  curriculum_content_ready: boolean
}

export interface StudentProfile {
  id: number
  name: string
  grade: string
  daily_goal_minutes: number
  voice_enabled: number
  voice_speed: number
  theme: string
  notifications_enabled: number
  onboarding_completed: number
  preferred_language?: string
  preferred_voice_id?: string
  user_id?: number | null
  current_streak: number
  best_streak: number
  last_streak_date: string | null
  updated_at: string
}

export interface LessonSession {
  id: number
  canonical_chapter_id: number
  grade: string
  subject: string
  book: string
  chapter: string
  chapter_number: string
  mode: 'lesson' | 'revision'
  status: 'in_progress' | 'paused' | 'completed'
  current_step_index: number
  total_steps: number
  progress_percent: number
  preferred_language?: string
  current_lesson_id?: number | null
  current_slide_index?: number
  completed_slides?: number[]
  narration_enabled?: number
  started_at: string
  updated_at: string
  completed_at: string | null
}

export interface SavedQuestion {
  id: number
  grade: string
  subject: string
  chapter: string
  question: string
  answer_summary: string
  source_reference: string
  created_at: string
}

export interface LearningSummary {
  profile: StudentProfile
  authenticated?: boolean
  email?: string | null
  streak_days: number
  best_streak: number
  completed_count: number
  in_progress_count: number
  latest_session: LessonSession | null
  sessions: LessonSession[]
  saved_questions: SavedQuestion[]
}

export interface KnowledgeSource {
  title: string
  grade: string
  subject: string
  chapter: string
  source_origin: 'source_derived' | 'ai_supplementary'
  page_or_timestamp_ref: string | null
  source_reference: string
}

export interface ChatConversation {
  id: number
  title: string
  grade: string | null
  subject: string | null
  chapter: string | null
  created_at: string
  updated_at: string
}

export interface ModelHealthEntry {
  model_id: string
  provider: string
  pricing_status: 'free' | 'paid' | 'unknown'
  available: boolean
  in_cooldown: boolean
  success_count: number
  rate_limit_count: number
  failure_count: number
  last_latency_ms: number | null
  last_success_at: string | null
}

export interface LLMStatus {
  configured: boolean
  available: boolean
  provider?: string | null
  base_url: string | null
  allow_paid?: boolean
  discovered_total_models: number
  eligible_models_count?: number
  verified_free_models: number
  primary_model: string | null
  lightweight_model: string | null
  fallback_models: string[]
  current_model_used?: string | null
  last_fallback_event?: {
    timestamp: string
    from_model: string
    to_model: string
    reason: string
  } | null
  model_health?: ModelHealthEntry[]
  code?: string
  error?: string | null
}

export interface ChapterConcept {
  id: number
  canonical_chapter_id: number
  concept_order: number
  title: string
  explanation: string
  everyday_example: string
  visual_diagram_type: string
  visual_diagram_data: string
  check_question: string
  hint_1: string
  hint_2: string
  simpler_explanation: string
  simpler_example: string
  source_origin: 'source_derived' | 'ai_independent'
  source_reference: string
}

export interface ConceptProgress {
  id: number
  concept_id: number
  status: 'not_started' | 'introduced' | 'needs_revision' | 'understood'
  attempts_count: number
  correct_count: number
  incorrect_count: number
  hints_used: number
  last_student_answer: string | null
  last_feedback: string | null
}

export interface ClassroomState {
  session: LessonSession
  concepts: ChapterConcept[]
  concept_progress: Record<number, ConceptProgress>
}

export type SlideType =
  | 'introduction'
  | 'concept_explanation'
  | 'definition'
  | 'diagram'
  | 'comparison'
  | 'step_by_step'
  | 'worked_example'
  | 'real_world_application'
  | 'mcq'
  | 'true_false'
  | 'short_answer'
  | 'knowledge_check'
  | 'recap'

export interface ChapterLesson {
  id: number
  canonical_chapter_id: number
  lesson_order: number
  title: string
  topics: string[]
  objectives: string[]
  estimated_minutes: number
  concepts: string[]
  recap_summary: string
  language: string
  source_origin: 'source_derived' | 'ai_independent'
  source_reference: string
}

export interface LessonSlide {
  id: number
  lesson_id: number
  slide_order: number
  slide_type: SlideType
  title: string
  content: {
    bullets?: string[]
    formula?: string
    summary?: string
    left?: { title: string; points: string[] }
    right?: { title: string; points: string[] }
  }
  narration_text: string
  diagram_spec: string
  question: {
    prompt?: string
    options?: string[]
    correct_answer?: string
    expected_points?: string
  }
  hint_1: string
  hint_2: string
  simpler_explanation: string
  source_origin: 'source_derived' | 'ai_independent'
  stored_visual?: {
    visual_version: number
    model_used: string
    visual: WhiteboardPayload
  }
}

export interface SlideAttempt {
  id: number
  slide_id: number
  student_answer: string
  is_correct: number
  feedback: string
  hints_used: number
}

export interface SlideClassroomBundle {
  session: LessonSession
  lesson: ChapterLesson | null
  slides: LessonSlide[]
  attempts: Record<number, SlideAttempt>
}

export interface ChatMessage {
  id: number
  conversation_id: number
  role: 'student' | 'mimo'
  content: string
  attachment_name: string | null
  attachment_type: string | null
  sources: KnowledgeSource[]
  response_kind: string
  created_at: string
}

export type WhiteboardElementType =
  | 'heading'
  | 'text'
  | 'equation'
  | 'step'
  | 'arrow'
  | 'underline'
  | 'highlight'
  | 'annotation'
  | 'table'
  | 'chart'
  | 'flowchart'
  | 'diagram'

export interface WhiteboardElement {
  type: WhiteboardElementType
  text?: string
  latex?: string
  target?: string
  label?: string
  from?: string
  to?: string
  headers?: string[]
  rows?: string[][]
  items?: { label: string; value?: number; text?: string }[]
  nodes?: { id: string; label: string }[]
  edges?: { from: string; to: string; label?: string }[]
  color?: string
}

export interface Scene3DObject {
  id: string
  primitive: 'sphere' | 'box' | 'cylinder' | 'cone' | 'torus' | 'ring' | 'bond' | 'arrow'
  label?: string
  position: [number, number, number]
  rotation?: [number, number, number]
  scale?: [number, number, number]
  color?: string
  from?: [number, number, number]
  to?: [number, number, number]
  radius?: number
  height?: number
  highlight?: boolean
}

export interface Scene3DSpec {
  title: string
  subject_domain?: string
  scene_type?: string
  description?: string
  caption?: string
  camera_position: [number, number, number]
  focus_target?: [number, number, number]
  segment_duration_sec?: number
  animate?: 'none' | 'orbit' | 'pulse' | 'flow'
  highlight_sequence?: Array<{ object_id: string; label: string; caption: string }>
  objects: Scene3DObject[]
}

export interface WhiteboardPayload {
  slide_title: string
  narration: string
  elements: WhiteboardElement[]
  scene_3d: Scene3DSpec | null
  understanding_question: string
}

export interface ClassroomVisualResponse {
  cached: boolean
  model_used: string
  language: string
  visual: WhiteboardPayload
}

export interface AuthResponse {
  token: string
  expires_at: string
  user: { id: number; email: string; role: string }
  profile: StudentProfile
}

export interface VoiceStatus {
  cloud_configured: boolean
  mithi_configured?: boolean
  active_providers: string[]
  fallback_provider: string
  stt_configured: boolean
  stt_provider: string
  languages: Record<
    string,
    {
      code: string
      tier: 'primary' | 'expandable'
      voices: Array<{ id: string; label: string; gender: string }>
    }
  >
}

export interface VoiceSynthesizeResponse {
  provider: string
  language: string
  bcp47: string
  voice_id: string
  audio_base64: string
  mime_type: string
  duration_ms: number
  chunks: Array<{
    chunk_index: number
    text: string
    start_ms: number
    end_ms: number
    duration_ms: number
    audio_base64?: string
  }>
  fallback_to_browser: boolean
  unsupported_language?: boolean
  fallback_message: string
  cached: boolean
}

export interface JourneyQuestion {
  topic_index?: number
  question_type: 'mcq' | 'true_false' | 'match' | 'short_answer' | 'application'
  prompt: string
  options?: string[]
  pairs?: Record<string, string>
  correct_answer?: string
  expected_points?: string
  explanation?: string
  difficulty?: 'easy' | 'medium' | 'hard'
}

export interface JourneyConcept {
  title: string
  explanation: string
  real_world_example: string
  visual_medium: string
  medium_reason?: string
  duration_sec?: number
  diagram_nodes?: string[]
  scene_3d?: Scene3DSpec | null
  narration_segments?: Array<{
    caption: string
    highlighted_terms?: string[]
    duration_sec?: number
  }>
  understanding_check?: {
    prompt: string
    expected_points?: string
  }
}

export interface JourneyTopic {
  topic_order: number
  title: string
  opening_question: string
  concepts: JourneyConcept[]
  quiz: JourneyQuestion[]
}

export interface ChapterJourney {
  id: number
  canonical_chapter_id: number
  curriculum_version: number
  journey_version: number
  language: string
  model_used: string
  intro: {
    what_about: string
    why_learn: string
    outcomes: string[]
    real_world_connection: string
    narration: string
  }
  topics: JourneyTopic[]
  revision: {
    summary: string
    key_definitions: string[]
    key_formulas: string[]
  }
  assessment: JourneyQuestion[]
}

export interface StudentChapterProgress {
  id: number
  student_id: number
  canonical_chapter_id: number
  journey_id: number
  current_stage: 'intro' | 'topic' | 'topic_quiz' | 'revision' | 'assessment' | 'completed'
  current_topic_index: number
  completed_topics: number[]
  topic_scores: Record<string, { correct: number; total: number }>
  weak_topics: number[]
  assessment_score: number | null
  assessment_completed: number
}

export interface JourneyQuizResult {
  is_correct: boolean
  feedback: string
  mascot_mood: MascotMood
  next_difficulty: string
  suggest_reexplain: boolean
  topic_scores: Record<string, { correct: number; total: number }>
  weak_topics: number[]
}
