import { memo, useEffect, useState } from 'react'

/**
 * KaTeX is loaded on demand: pages without equations never download it.
 * The module (and its stylesheet) is cached after the first request.
 */
type Katex = typeof import('katex').default
let katexPromise: Promise<Katex> | null = null

function loadKatex(): Promise<Katex> {
  if (!katexPromise) {
    katexPromise = Promise.all([import('katex'), import('katex/dist/katex.min.css')]).then(
      ([mod]) => mod.default
    )
  }
  return katexPromise
}

function useKatex(): Katex | null {
  const [katex, setKatex] = useState<Katex | null>(null)
  useEffect(() => {
    let active = true
    loadKatex()
      .then((k) => active && setKatex(() => k))
      .catch(() => {
        /* offline or blocked: callers render the plain-text fallback */
      })
    return () => {
      active = false
    }
  }, [])
  return katex
}

function render(katex: Katex, tex: string, displayMode: boolean): string | null {
  try {
    return katex.renderToString(tex, { displayMode, throwOnError: true, output: 'htmlAndMathml' })
  } catch {
    return null
  }
}

/** Normalise what a lesson author is likely to write into something KaTeX parses. */
function normaliseFormula(raw: string): string {
  return raw
    .trim()
    .replace(/^\$\$?|\$\$?$/g, '')
    .replace(/\*/g, '\\cdot ')
    .replace(/÷/g, '\\div ')
    .replace(/≈/g, '\\approx ')
    .replace(/≠/g, '\\neq ')
    .replace(/≤/g, '\\leq ')
    .replace(/≥/g, '\\geq ')
}

/** A whole string that is a formula (lesson slide formula line). */
export const Formula = memo(function Formula({ source, block = true }: { source: string; block?: boolean }) {
  const katex = useKatex()
  const html = katex ? render(katex, normaliseFormula(source), block) : null
  if (!html) {
    return <span className="math-fallback">{source}</span>
  }
  return (
    <span
      className={block ? 'math-block' : 'math-inline'}
      // KaTeX output is generated from a parsed tree with trust disabled; it contains no raw user HTML.
      dangerouslySetInnerHTML={{ __html: html }}
    />
  )
})

/** Inline math token: `$...$` (not currency) or `\( ... \)`. */
export const InlineMath = memo(function InlineMath({ tex }: { tex: string }) {
  const katex = useKatex()
  const html = katex ? render(katex, tex, false) : null
  if (!html) return <span className="math-fallback">{tex}</span>
  return <span className="math-inline" dangerouslySetInnerHTML={{ __html: html }} />
})

export const MathBlock = memo(function MathBlock({ tex }: { tex: string }) {
  const katex = useKatex()
  const html = katex ? render(katex, tex, true) : null
  if (!html) return <div className="math-fallback">{tex}</div>
  return <div className="math-block" dangerouslySetInnerHTML={{ __html: html }} />
})
