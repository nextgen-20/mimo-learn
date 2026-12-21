import { useEffect, useState } from 'react'
import {
  AlertCircle,
  Book,
  ChevronLeft,
  ChevronRight,
  GraduationCap,
  Lock,
  RefreshCw,
  Search,
} from 'lucide-react'
import { mimoApi } from '../api/client'
import { ResourceIcon } from '../components/ResourceIcon'
import { SubjectIcon } from '../components/SubjectIcon'
import type {
  ChapterItem,
  ChapterOutline,
  GradeInfo,
  ResourceItem,
  SubjectWithBooks,
} from '../types/mimo'

interface ExplorePageProps {
  initialGrade: string
  initialSubject?: string | null
  initialBook?: string | null
  initialChapter?: string | null
  onRouteChange?: (route: {
    grade: string
    subject: string | null
    book: string | null
    chapter: string | null
  }) => void
  onStartLesson: (params: {
    grade: string
    subject: string
    book: string
    chapter: string
    chapter_number?: string
    mode?: 'lesson' | 'revision'
  }) => void
}

const TILE_PASTELS = [
  'rgba(139, 92, 246, 0.22)',
  'rgba(245, 158, 11, 0.2)',
  'rgba(16, 185, 129, 0.2)',
  'rgba(59, 130, 246, 0.22)',
  'rgba(236, 72, 153, 0.2)',
]

function StatusBadge({ status }: { status: ResourceItem['processing_status'] }) {
  if (status === 'Processed') return <span className="badge badge-mint">Processed</span>
  if (status === 'Permission required') {
    return (
      <span className="badge badge-yellow">
        <Lock size={12} /> Permission required
      </span>
    )
  }
  if (status === 'Restricted' || status === 'Failed') {
    return <span className="badge badge-pink">{status}</span>
  }
  return <span className="badge badge-blue">{status}</span>
}

export function ExplorePage({
  initialGrade,
  initialSubject = null,
  initialBook = null,
  initialChapter = null,
  onRouteChange,
  onStartLesson,
}: ExplorePageProps) {
  const [grades, setGrades] = useState<GradeInfo[]>([])
  const [selectedGrade, setSelectedGrade] = useState(initialGrade)
  const [subjects, setSubjects] = useState<SubjectWithBooks[]>([])
  const [selectedSubject, setSelectedSubject] = useState<string | null>(initialSubject)
  const [selectedBook, setSelectedBook] = useState<string | null>(initialBook)
  const [chapters, setChapters] = useState<ChapterItem[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedChapter, setSelectedChapter] = useState<ChapterItem | null>(null)
  const [detail, setDetail] = useState<{
    outline: ChapterOutline
    resources: ResourceItem[]
  } | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    mimoApi
      .getGrades()
      .then((res) => setGrades(res.grades))
      .catch((err) => setError(err.message))
  }, [])

  useEffect(() => {
    setSelectedGrade(initialGrade)
  }, [initialGrade])

  useEffect(() => {
    setSelectedSubject(initialSubject)
  }, [initialSubject])

  useEffect(() => {
    setSelectedBook(initialBook)
  }, [initialBook])

  const syncRoute = (
    grade: string,
    subject: string | null,
    book: string | null,
    chapter: string | null
  ) => {
    onRouteChange?.({ grade, subject, book, chapter })
  }

  useEffect(() => {
    if (!selectedGrade) return
    setLoading(true)
    setError(null)
    mimoApi
      .getSubjects(selectedGrade)
      .then((res) => {
        setSubjects(res.subjects)
        if (selectedSubject && !res.subjects.some((s) => s.subject === selectedSubject)) {
          setSelectedSubject(null)
          setSelectedBook(null)
          setChapters([])
          setSelectedChapter(null)
          setDetail(null)
        }
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [selectedGrade])

  useEffect(() => {
    if (!selectedGrade || !selectedSubject || !selectedBook) {
      setChapters([])
      return
    }
    setLoading(true)
    setError(null)
    mimoApi
      .getChapters(selectedGrade, selectedSubject, selectedBook, searchQuery || undefined)
      .then((res) => {
        setChapters(res.chapters)
        if (initialChapter && !selectedChapter) {
          const match = res.chapters.find((c) => c.chapter_name === initialChapter)
          if (match) {
            setSelectedChapter(match)
            mimoApi
              .getChapterDetail(
                selectedGrade,
                selectedSubject,
                match.book,
                match.chapter_name,
                match.chapter_number
              )
              .then((d) => setDetail(d))
              .catch((err) => setError(err.message))
          }
        }
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [selectedGrade, selectedSubject, selectedBook, searchQuery])

  const openChapter = (ch: ChapterItem) => {
    setSelectedChapter(ch)
    syncRoute(selectedGrade, selectedSubject, selectedBook, ch.chapter_name)
    setLoading(true)
    setError(null)
    mimoApi
      .getChapterDetail(
        selectedGrade,
        selectedSubject || '',
        ch.book,
        ch.chapter_name,
        ch.chapter_number
      )
      .then((res) => setDetail(res))
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }

  const activeSubjectObj = subjects.find((s) => s.subject === selectedSubject) || null

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <div>
          <h1 className="page-title">Explore Curriculum</h1>
          <nav className="breadcrumbs" aria-label="Curriculum breadcrumbs">
            <button
              type="button"
              className="breadcrumb-btn"
              onClick={() => {
                setSelectedSubject(null)
                setSelectedBook(null)
                setSelectedChapter(null)
                setDetail(null)
                syncRoute(selectedGrade, null, null, null)
              }}
            >
              {selectedGrade}
            </button>
            {selectedSubject && (
              <>
                <ChevronRight size={14} />
                <button
                  type="button"
                  className="breadcrumb-btn"
                  onClick={() => {
                    setSelectedBook(null)
                    setSelectedChapter(null)
                    setDetail(null)
                    syncRoute(selectedGrade, selectedSubject, null, null)
                  }}
                >
                  {selectedSubject}
                </button>
              </>
            )}
            {selectedBook && (
              <>
                <ChevronRight size={14} />
                <button
                  type="button"
                  className="breadcrumb-btn"
                  onClick={() => {
                    setSelectedChapter(null)
                    setDetail(null)
                    syncRoute(selectedGrade, selectedSubject, selectedBook, null)
                  }}
                >
                  {selectedBook}
                </button>
              </>
            )}
            {selectedChapter && (
              <>
                <ChevronRight size={14} />
                <span style={{ color: 'var(--text)' }}>{selectedChapter.chapter_name}</span>
              </>
            )}
          </nav>
        </div>

        <div style={{ minWidth: 230 }}>
          <select
            className="select"
            aria-label="Select grade"
            value={selectedGrade}
            onChange={(e) => {
              const g = e.target.value
              setSelectedGrade(g)
              setSelectedSubject(null)
              setSelectedBook(null)
              setSelectedChapter(null)
              setDetail(null)
              syncRoute(g, null, null, null)
            }}
          >
            {grades.map((g) => (
              <option key={g.id} value={g.name}>
                {g.name} ({g.subject_count} subjects · {g.chapter_count} chapters)
              </option>
            ))}
          </select>
        </div>
      </div>

      {error && (
        <div className="card" style={{ borderColor: 'rgba(244, 63, 94, 0.45)', background: 'var(--surface-error)', display: 'flex', gap: 10 }}>
          <AlertCircle size={20} color="#9C2454" />
          <span>{error}</span>
        </div>
      )}

      {/* Page 4: Chapter Overview */}
      {selectedChapter && detail ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <button
            type="button"
            className="btn btn-ghost"
            style={{ alignSelf: 'flex-start' }}
            onClick={() => {
              setSelectedChapter(null)
              setDetail(null)
              syncRoute(selectedGrade, selectedSubject, selectedBook, null)
            }}
          >
            <ChevronLeft size={18} />
            <span>Back to Chapters</span>
          </button>

          <div className="card">
            <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 14 }}>
              <div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 8 }}>
                  <span className="badge badge-purple">{selectedGrade}</span>
                  <span className="badge badge-blue">{selectedSubject}</span>
                  <span className="badge badge-mint">{selectedChapter.book}</span>
                  {selectedChapter.chapter_number && (
                    <span className="badge badge-yellow">Chapter {selectedChapter.chapter_number}</span>
                  )}
                </div>
                <h2 style={{ fontSize: '1.35rem', fontWeight: 900 }}>
                  {selectedChapter.chapter_name}
                </h2>
              </div>

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() =>
                    onStartLesson({
                      grade: selectedGrade,
                      subject: selectedSubject || '',
                      book: selectedChapter.book,
                      chapter: selectedChapter.chapter_name,
                      chapter_number: selectedChapter.chapter_number,
                      mode: 'lesson',
                    })
                  }
                >
                  <GraduationCap size={18} />
                  <span>Start 1-on-1 Lesson</span>
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() =>
                    onStartLesson({
                      grade: selectedGrade,
                      subject: selectedSubject || '',
                      book: selectedChapter.book,
                      chapter: selectedChapter.chapter_name,
                      chapter_number: selectedChapter.chapter_number,
                      mode: 'revision',
                    })
                  }
                >
                  <RefreshCw size={17} />
                  <span>Revision</span>
                </button>
              </div>
            </div>
          </div>

          <div className="card">
            <h3 className="section-title">Learning Objectives & Concepts</h3>
            {detail.outline.curriculum_content_ready ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {Object.entries(detail.outline.source_derived_outline).map(([ktype, items]) => (
                  <div key={ktype} style={{ padding: 12, borderRadius: 12, background: 'var(--surface-sub)' }}>
                    <strong style={{ textTransform: 'capitalize' }}>{ktype.replace('_', ' ')}</strong>
                    <ul style={{ margin: '6px 0 0 18px' }}>
                      {items.map((it, i) => (
                        <li key={i}>{it.content}</li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            ) : (
              <div className="muted">
                Launch the 1-on-1 Classroom above for Mimo&apos;s step-by-step interactive explanation of this chapter.
              </div>
            )}
          </div>

          {detail.resources.length > 0 && (
            <div className="card">
              <h3 className="section-title">
                <span>Chapter Resources ({detail.resources.length})</span>
              </h3>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {detail.resources.map((res) => (
                  <div
                    key={res.id}
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 12,
                      padding: '10px 14px',
                      borderRadius: 14,
                      border: '1px solid var(--border)',
                      background: 'var(--surface-sub)',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 200 }}>
                      <ResourceIcon type={res.resource_type} />
                      <div>
                        <div style={{ fontWeight: 800, fontSize: '0.94rem' }}>{res.label}</div>
                        <div className="muted" style={{ fontSize: '0.78rem' }}>
                          {res.platform}
                        </div>
                      </div>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <StatusBadge status={res.processing_status} />
                      {res.classification === 'valid_http_url' && res.raw_value && (
                        <a
                          href={res.raw_value}
                          target="_blank"
                          rel="noreferrer"
                          className="btn btn-ghost"
                          style={{ minHeight: 34, padding: '4px 10px', fontSize: '0.8rem', textDecoration: 'none' }}
                        >
                          Open
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : selectedSubject && selectedBook ? (
        /* Page 3: Chapters Grid with Square 1:1 Number Tiles */
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                setSelectedBook(null)
                setSearchQuery('')
                syncRoute(selectedGrade, selectedSubject, null, null)
              }}
            >
              <ChevronLeft size={18} />
              <span>Back to Books</span>
            </button>

            <div style={{ position: 'relative', flex: 1, maxWidth: 340, minWidth: 200 }}>
              <Search
                size={16}
                style={{ position: 'absolute', left: 12, top: 14, color: 'var(--text-muted)' }}
              />
              <input
                type="text"
                className="input"
                style={{ paddingLeft: 36 }}
                placeholder="Search chapters..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
            </div>
          </div>

          {loading ? (
            <div className="card muted">Loading chapters for {selectedBook}...</div>
          ) : chapters.length === 0 ? (
            <div className="card muted">No chapters match your search.</div>
          ) : (
            <div className="chapter-grid">
              {chapters.map((ch, idx) => {
                const tileBg = TILE_PASTELS[idx % TILE_PASTELS.length]
                const numLabel = ch.chapter_number || String(idx + 1)
                return (
                  <button
                    key={ch.canonical_chapter_id}
                    type="button"
                    className={`card card-interactive chapter-card ${
                      selectedChapter?.canonical_chapter_id === ch.canonical_chapter_id ? 'selected' : ''
                    }`}
                    onClick={() => openChapter(ch)}
                  >
                    <div className="chapter-num-tile" style={{ background: tileBg }}>
                      {numLabel}
                    </div>
                    <div style={{ fontWeight: 800, fontSize: '0.94rem', color: 'var(--text)', lineHeight: 1.3 }}>
                      {ch.chapter_name}
                    </div>
                    <div className="progress-track">
                      <div className="progress-fill" style={{ width: `${ch.progress_percent}%` }} />
                    </div>
                    <div className="muted" style={{ fontSize: '0.76rem' }}>
                      {ch.resource_count} resources · {ch.progress_percent}%
                    </div>
                  </button>
                )
              })}
            </div>
          )}
        </div>
      ) : selectedSubject ? (
        /* Page 2: Books Page */
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <button
            type="button"
            className="btn btn-ghost"
            style={{ alignSelf: 'flex-start' }}
            onClick={() => {
              setSelectedSubject(null)
              syncRoute(selectedGrade, null, null, null)
            }}
          >
            <ChevronLeft size={18} />
            <span>Back to Subjects</span>
          </button>

          {loading ? (
            <div className="card muted">Loading books for {selectedSubject}...</div>
          ) : !activeSubjectObj || activeSubjectObj.books.length === 0 ? (
            <div className="card muted">No books found for {selectedSubject}.</div>
          ) : (
            <div className="grid-3">
              {activeSubjectObj.books.map((b, idx) => {
                const tint = TILE_PASTELS[idx % TILE_PASTELS.length]
                return (
                  <button
                    key={b.book}
                    type="button"
                    className="card card-interactive"
                    style={{ textAlign: 'left', display: 'flex', flexDirection: 'column', gap: 12 }}
                    onClick={() => {
                      setSelectedBook(b.book)
                      syncRoute(selectedGrade, selectedSubject, b.book, null)
                    }}
                  >
                    <div className="subject-icon-box" style={{ background: tint, color: 'var(--text)', alignSelf: 'flex-start' }}>
                      <Book size={22} />
                    </div>
                    <div style={{ fontWeight: 800, fontSize: '1.04rem', color: 'var(--text)' }}>
                      {b.book}
                    </div>
                    <div className="muted" style={{ fontSize: '0.84rem' }}>
                      {selectedSubject} · {b.canonical_chapter_count}{' '}
                      {b.canonical_chapter_count === 1 ? 'chapter' : 'chapters'}
                    </div>
                  </button>
                )
              })}
            </div>
          )}
        </div>
      ) : (
        /* Page 1: Subjects Grid */
        loading ? (
          <div className="card muted">Loading subjects for {selectedGrade}...</div>
        ) : subjects.length === 0 ? (
          <div className="card muted">No subjects found for {selectedGrade}.</div>
        ) : (
          <div className="subject-grid">
            {subjects.map((subj) => {
              const totalChaps = subj.books.reduce((a, b) => a + b.canonical_chapter_count, 0)
              return (
                <button
                  key={subj.subject}
                  type="button"
                  className="card card-interactive subject-tile"
                  onClick={() => {
                    setSelectedSubject(subj.subject)
                    setSelectedBook(null)
                    syncRoute(selectedGrade, subj.subject, null, null)
                  }}
                >
                  <SubjectIcon subject={subj.subject} size={20} />
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 800, fontSize: '0.92rem', color: 'var(--text)', lineHeight: 1.25 }}>
                      {subj.subject}
                    </div>
                    <div className="muted" style={{ fontSize: '0.76rem' }}>
                      {subj.books.length} {subj.books.length === 1 ? 'book' : 'books'} · {totalChaps} ch.
                    </div>
                  </div>
                </button>
              )
            })}
          </div>
        )
      )}
    </div>
  )
}
