# Mimo — Tuto Classroom UI Technical Analysis & Proposal

> **Scope & Guardrails:** Independent technical comparison and architecture proposal for Mimo based on an audit of the existing Mimo codebase and the supplied Tuto DevTools reference notes (treated as reference observations, not private source code). No Mimo code was modified for this report.

---

## 1. Existing Mimo Implementation

### 1.1 Whiteboard & 3D Visualization Architecture
- **Structured AI Whiteboard (`frontend/src/components/WhiteboardRenderer.tsx`)**:
  - Renders structured JSON `WhiteboardPayload` elements (`heading`, `text`, `equation`, `step`, `arrow`, `underline`, `highlight`, `annotation`, `table`, `chart`, `flowchart`, `diagram`) rather than freehand SVG paths.
  - Uses inline SVG selectively (e.g., curved heading underlines `viewBox="0 0 160 8"` and progress bars), with `'Kalam'` handwriting typography on a dotted `#FFFEFA` canvas.
  - No freehand pen/eraser pointer portals, `<path d="M... L...">` stroke drawing, or undo/redo drawing stack currently exists.
- **Standard Slide Whiteboard (`frontend/src/components/SlideRenderer.tsx`)**:
  - Renders 13 structured slide types (`introduction`, `diagram`, `worked_example`, `mcq`, `recap`, etc.) inside `.whiteboard` (`min-height: 440px`, `border-radius: 24px`, `padding: 26px`).
  - Splits `diagram_spec` (`A -> B -> C`) into HTML pill nodes; no interactive SVG canvas scaling or pointer-coordinate mapping.
- **3D Visualization (`frontend/src/components/Scene3DViewer.tsx`)**:
  - Uses Three.js (`THREE.WebGLRenderer`) + `OrbitControls` with validated `Scene3DSpec` primitives (`sphere`, `box`, `cylinder`, `cone`, `torus`, `ring`, `bond`, `arrow`), `ResizeObserver` responsiveness, projected 2D HTML labels (`pointer-events: none`), guided camera focus buttons, Reset View, GPU geometry/material disposal on unmount, and a 2D summary fallback if WebGL is unavailable.

### 1.2 Classroom Layout (`frontend/src/pages/ClassroomPage.tsx` & `frontend/src/styles/mimo.css`)
- **Shell**: `.mimo-shell` uses a `248px` sticky left sidebar (`.mimo-sidebar`) on desktop (`>=1024px`) and a sticky `.mimo-mobile-topbar` (`z-index: 30`) + 5-item `.mimo-bottom-nav` on mobile/tablet (`<=1023px`).
- **Classroom Grid**: `.classroom-grid` (`grid-template-columns: minmax(0, 1.35fr) 360px`, collapsing to `1fr` at `<=1120px`) places `.whiteboard` on the left and the **Ask Mimo During Lesson** chat sidebar on the right.
- **Lesson Header & Progress**: Top `.card` shows Grade/Subject/Duration/Language badges, chapter title, and action buttons (`Outline`, `Pause`/`Complete`), followed by a separate progress card and `.whiteboard` toolbar. Neither the lesson header nor the playback controls are sticky on desktop scroll.
- **Full-Screen Play**: `WhiteboardRenderer.tsx` renders a `role="dialog"` fixed overlay (`z-index: 9999`, `maxWidth: 1180px`, `height: 92vh`) with side-by-side handwriting board and 3D viewer.

### 1.3 Teaching Synchronization (`frontend/src/tts/ttsEngine.ts`, `WhiteboardRenderer.tsx`, `ClassroomPage.tsx`)
- **TTS Engine**: `BrowserSpeechSynthesisEngine` splits text into sentences (`splitSentences`) and chains `SpeechSynthesisUtterance` sequentially via `utt.onend`.
- **Observed Synchronization & Race Conditions**:
  1. **Timer vs. TTS Drift**: `WhiteboardRenderer.tsx` runs an independent `1100ms` `setInterval` alongside `ttsEngine.speak(...)` `onSentenceStart` callbacks. On fast or slow voices, visual element reveal and spoken sentences can drift out of sync.
  2. **Rapid/Silent Browser `SpeechSynthesis` Events**: In headless or restricted browsers where `SpeechSynthesisUtterance` ends/errors immediately, `onSentenceStart` previously fast-forwarded all steps in `<100ms` (mitigated with a `450ms` timestamp guard, though sentence-to-element mapping remains approximate).
  3. **Interrupt & Resume**: `handleInterruptAsk` in `ClassroomPage.tsx` pauses `ttsEngine` and saves `savedSlideIndex` when triggering Chat-to-Whiteboard, then restores the slide via **Return to Lesson**; however, `WhiteboardRenderer`'s local `revealedCount` and `playState` reset whenever `visual` changes, and `activeLang` switches reload slides asynchronously without locking pending narration.

### 1.4 Visual Design Tokens (`frontend/src/styles/mimo.css` & `frontend/src/index.css`)
- **Active Mimo Tokens (`mimo.css`)**:
  - Background `--bg: #F8F7FF`, Surface `--surface: #FFFFFF`, Primary `--primary: #7956E8`, Secondary `--secondary: #A48AF4`, Pastels (`#FFF0B8`, `#FFE2ED`, `#DDF6E9`, `#E2EEFF`), Text `--text: #28243A`, Muted `--text-muted: #77738B`, Border `--border: #EAE6F8`.
  - Radii: `--radius-lg: 22px`, `--radius-md: 16px`, `--radius-sm: 12px`; Whiteboard: `24px`.
  - Typography: `'Nunito'` UI font, `'Kalam'` board handwriting.
- **Token Conflict Note**: `frontend/src/index.css` still contains default Vite template `:root` rules (`--accent: #aa3bff`, `#root { width: 1126px; text-align: center; }`) that conflict with `mimo.css` if specificity/import order shifts. Also, `WhiteboardRenderer.tsx` and `Scene3DViewer.tsx` rely on inline styles rather than shared CSS classes because Tailwind is not installed.

---

## 2. Tuto Reference Observations vs. Mimo

| Area | Tuto Reference Observations | Current Mimo Implementation | Key Difference |
| :--- | :--- | :--- | :--- |
| **Whiteboard Surface** | Hybrid SVG (`viewBox="1084x600"`) scaled to client (`~725x401`), `<path d="M... L...">` strokes | Structured HTML/CSS elements + selective inline SVG + Three.js 3D canvas | Mimo renders semantic blocks & 3D scenes; Tuto uses a fixed-aspect SVG stroke overlay |
| **Coordinate Mapping** | Observed `~1.494` scale factor (`1084 / rect.width`) | `Scene3DViewer` projects 3D->2D via camera matrix; no 2D pointer-to-SVG mapping | Mimo needs responsive `getViewBoxCoords` only if adding interactive SVG drawing/annotations |
| **Cursor Portals** | Fixed `pointer-events: none` Pen/Eraser portals (`z: 10k`) | Label overlay uses `pointer-events: none`; no pen/eraser cursor | Mimo has no live pen-tip animation or student-drawable scratchpad |
| **Audio Sync** | Chunked `.mp3` audio + timestamp script in Zustand store | Browser `SpeechSynthesis` sentence loop + `1100ms` interval in component state | Mimo’s TTS lacks deterministic word/element timestamps and depends on OS voice packs |
| **Layout & Glass** | Responsive Web Shell, sticky header (`z: 30`), `glassCard`, `16px` radii | Sticky sidebar/mobile topbar, non-sticky classroom header, solid white `.card` (`22px` radii) | Mimo’s classroom header scrolls away and lacks a floating glass transport dock |
| **Simulations** | Scaled iframe/container (`/sim-studio/.../raw`) | Native WebGL `Scene3DViewer.tsx` (`three` + `OrbitControls`) | Mimo’s 3D viewer is native, zero-iframe, and subject-aware |

---

## 3. Recommended Improvements (Proposal)

### 3.1 Hybrid SVG Annotation Layer (Extending `WhiteboardRenderer.tsx`, Not Rebuilding)
Keep Mimo’s structured AI `WhiteboardPayload` (accessible, searchable, screen-reader friendly) and add an **optional responsive SVG overlay** (`viewBox="0 0 1000 600"`, `preserveAspectRatio="xMidYMid meet"`) layered over the board for:
1. **Animated AI Pen/Highlighter Strokes**: Render `highlight`, `underline`, and `arrow` elements as animated SVG `<path>` elements (`stroke-dasharray` / `stroke-dashoffset`) with an optional `pointer-events: none` Mimo Pen badge following the active element’s tip.
2. **Student Scratchpad / Ink Annotations**: Allow students to draw/circle on the board using pointer events (`PointerEvent`) mapped dynamically via `getBoundingClientRect()` (never a hardcoded `1.494` scale factor):
   ```ts
   function getViewBoxCoords(e: PointerEvent, svg: SVGSVGElement) {
     const rect = svg.getBoundingClientRect()
     const vb = svg.viewBox.baseVal
     return {
       x: Number((((e.clientX - rect.left) / rect.width) * vb.width).toFixed(2)),
       y: Number((((e.clientY - rect.top) / rect.height) * vb.height).toFixed(2)),
     }
   }
   ```
3. **Undo/Redo & Ephemeral State**: Maintain a simple `strokes[]` / `redoStack[]` array in React state (persisted per session/slide in `localStorage` or `lesson_sessions` if needed) with `pointer-events: none` on the pen/eraser cursor portal so underlying buttons remain clickable.

### 3.2 Classroom Layout & Full-Screen Polish
- **Sticky Classroom Header (`z-index: 25`)**: Make the lesson title, Grade/Subject badges, progress bar, and **Play AI Whiteboard & 3D** / **Full-Screen Play** toggle sticky at the top of `.classroom-grid` on desktop (`backdrop-filter: blur(10px)`, `rgba(255,255,255,0.88)`).
- **Floating Glass Control Dock**: In Full-Screen Play mode, move Play/Pause/Replay/Skip/Pen/Mute into a compact bottom-center floating glass pill (`rgba(255, 254, 250, 0.86)`, `backdrop-filter: blur(12px)`, `16px` radius, subtle `--shadow-md`) so the whiteboard + 3D canvas occupy maximum vertical space.
- **Responsive Split**: Keep `.classroom-grid` (`1.35fr` board / `360px` Ask Mimo) on desktop and single-column stacked on `<=1120px`, preserving Mimo’s 5-item mobile bottom nav.

### 3.3 Deterministic Teaching Synchronization
Replace the dual `setInterval` + `onSentenceStart` mechanism with a **single unified timeline controller**:
- Pair each `WhiteboardElement` with a `narration_cue` index (or compute element durations proportional to word count).
- When `ttsEngine` advances a sentence, advance the board step **only** to that cue; if TTS is muted or unavailable (`onError`), run the fallback timer as the sole driver so there is never dual-driver drift or premature completion.
- Use a centralized lightweight store (or `useReducer` context) for `playState`, `activeElementIndex`, `savedSlideIndex`, and `activeLang` so interrupting with **Ask Mimo** cleanly pauses the timeline and **Return to Lesson** resumes at the exact element/slide.

### 3.4 Visual Design Token Consolidation
- Clean up unused Vite defaults in [index.css](frontend/src/index.css) so [mimo.css](frontend/src/styles/mimo.css) is the single source of truth (`#F8F7FF` background, `#7956E8` primary purple, `#28243A` text, `16px`/`22px` radii, `'Nunito'` + `'Kalam'`).
- Add reusable `.glass-toolbar` and `.whiteboard-stage` classes in `mimo.css` instead of duplicating inline styles inside `WhiteboardRenderer.tsx` and `Scene3DViewer.tsx`.

---

## 4. Relevant Files & Components
- [ClassroomPage.tsx](frontend/src/pages/ClassroomPage.tsx) — Classroom layout, sticky header, Chat-to-Whiteboard integration, and lesson navigation.
- [WhiteboardRenderer.tsx](frontend/src/components/WhiteboardRenderer.tsx) — Progressive board reveal, Full-Screen Play modal, and proposed SVG annotation overlay.
- [Scene3DViewer.tsx](frontend/src/components/Scene3DViewer.tsx) — Three.js interactive 3D scenes, `OrbitControls`, and WebGL fallback.
- [SlideRenderer.tsx](frontend/src/components/SlideRenderer.tsx) — 13 structured slide types and question UI.
- [ttsEngine.ts](frontend/src/tts/ttsEngine.ts) — Browser `SpeechSynthesis` sentence narration engine.
- [mimo.css](frontend/src/styles/mimo.css) & [index.css](frontend/src/index.css) — Design tokens, `.classroom-grid`, `.whiteboard`, and responsive shell rules.

---

## 5. Implementation Risks
1. **Pointer-Event & Touch Conflicts on Mobile**: An interactive SVG drawing overlay can intercept vertical page scrolling on `375×812` / `390×844` viewports unless drawing mode is explicitly toggled (`touch-action: none` only when Pen/Eraser tool is active).
2. **Browser `SpeechSynthesis` Variability**: Without server-generated `.mp3` audio chunks, browser `SpeechSynthesis` timing varies across Chrome, Edge, Safari, and headless environments; any timeline sync must degrade gracefully to timer-driven playback when OS voices are absent or fire immediately.
3. **CSS Specificity Regressions**: Removing conflicting rules from `index.css` must be tested across all pages (Home, Explore, Classroom, Profile) to ensure no layout shifts or regressions to the square subject/chapter tiles.
4. **Performance on Low-End Mobile**: Combining Three.js WebGL rendering with dense SVG `<path>` stroke animations in Full-Screen Play mode requires throttling pointer-move path sampling (e.g., minimum `2px` distance delta) so SVG DOM nodes stay small.
