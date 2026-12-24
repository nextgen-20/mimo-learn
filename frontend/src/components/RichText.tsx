import { Fragment, memo, useState, type ReactNode } from 'react'
import { Check, Copy } from 'lucide-react'
import { InlineMath, MathBlock } from './MathText'

/**
 * Small, dependency-free renderer for tutor replies: paragraphs, headings,
 * lists, quotes, fenced code, inline code, bold/italic and LaTeX math.
 * Everything is emitted as React nodes (no raw HTML), so model output
 * cannot inject markup.
 */

type Block =
  | { kind: 'p'; text: string }
  | { kind: 'h'; text: string }
  | { kind: 'ul' | 'ol'; items: string[] }
  | { kind: 'quote'; text: string }
  | { kind: 'code'; lang: string; code: string }
  | { kind: 'math'; tex: string }

function parseBlocks(src: string): Block[] {
  const lines = src.replace(/\r\n/g, '\n').split('\n')
  const blocks: Block[] = []
  let i = 0

  const flushPara = (buf: string[]) => {
    const text = buf.join('\n').trim()
    if (text) blocks.push({ kind: 'p', text })
    buf.length = 0
  }

  const para: string[] = []
  while (i < lines.length) {
    const line = lines[i]

    const fence = line.match(/^```\s*([\w+-]*)\s*$/)
    if (fence) {
      flushPara(para)
      const code: string[] = []
      i++
      while (i < lines.length && !/^```\s*$/.test(lines[i])) code.push(lines[i++])
      i++ // closing fence (or EOF while a reply is still incomplete)
      blocks.push({ kind: 'code', lang: fence[1], code: code.join('\n') })
      continue
    }

    if (/^\s*\$\$\s*$/.test(line)) {
      flushPara(para)
      const tex: string[] = []
      i++
      while (i < lines.length && !/^\s*\$\$\s*$/.test(lines[i])) tex.push(lines[i++])
      i++
      blocks.push({ kind: 'math', tex: tex.join('\n') })
      continue
    }
    const oneLineMath = line.match(/^\s*\$\$(.+)\$\$\s*$/)
    if (oneLineMath) {
      flushPara(para)
      blocks.push({ kind: 'math', tex: oneLineMath[1] })
      i++
      continue
    }

    const heading = line.match(/^#{1,4}\s+(.*)$/)
    if (heading) {
      flushPara(para)
      blocks.push({ kind: 'h', text: heading[1] })
      i++
      continue
    }

    if (/^\s*[-*•]\s+/.test(line) || /^\s*\d+[.)]\s+/.test(line)) {
      flushPara(para)
      const ordered = /^\s*\d+[.)]\s+/.test(line)
      const items: string[] = []
      while (
        i < lines.length &&
        (ordered ? /^\s*\d+[.)]\s+/.test(lines[i]) : /^\s*[-*•]\s+/.test(lines[i]))
      ) {
        items.push(lines[i].replace(/^\s*(?:[-*•]|\d+[.)])\s+/, ''))
        i++
      }
      blocks.push({ kind: ordered ? 'ol' : 'ul', items })
      continue
    }

    if (/^>\s?/.test(line)) {
      flushPara(para)
      const q: string[] = []
      while (i < lines.length && /^>\s?/.test(lines[i])) q.push(lines[i++].replace(/^>\s?/, ''))
      blocks.push({ kind: 'quote', text: q.join('\n') })
      continue
    }

    if (line.trim() === '') {
      flushPara(para)
      i++
      continue
    }

    para.push(line)
    i++
  }
  flushPara(para)
  return blocks
}

const INLINE =
  /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\\\([^)\n]+\\\)|\$(?=[^\s$])[^$\n]*[^\s$]\$|(?<![*\w])\*(?=[^\s*])[^*\n]*[^\s*]\*(?![*\w]))/g

export function renderInline(text: string): ReactNode[] {
  const out: ReactNode[] = []
  let last = 0
  let key = 0
  for (const m of text.matchAll(INLINE)) {
    const idx = m.index ?? 0
    const tok = m[0]
    if (idx > last) out.push(text.slice(last, idx))

    if (tok.startsWith('`')) {
      out.push(<code key={key++}>{tok.slice(1, -1)}</code>)
    } else if (tok.startsWith('**') || tok.startsWith('__')) {
      out.push(<strong key={key++}>{renderInline(tok.slice(2, -2))}</strong>)
    } else if (tok.startsWith('\\(')) {
      out.push(<InlineMath key={key++} tex={tok.slice(2, -2)} />)
    } else if (tok.startsWith('$')) {
      const inner = tok.slice(1, -1)
      // "$5 and $10" is money, not math.
      if (/^\d[\d,.]*$/.test(inner)) out.push(tok)
      else out.push(<InlineMath key={key++} tex={inner} />)
    } else {
      out.push(<em key={key++}>{tok.slice(1, -1)}</em>)
    }
    last = idx + tok.length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

function CodeBlock({ lang, code }: { lang: string; code: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      /* clipboard unavailable: leave the button unchanged */
    }
  }
  return (
    <div className="code-block">
      <div className="code-head">
        <span>{lang || 'code'}</span>
        <button type="button" className="copy-btn" onClick={copy} aria-label="Copy code">
          {copied ? <><Check size={12} /> Copied</> : <><Copy size={12} /> Copy</>}
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  )
}

export const RichText = memo(function RichText({ text }: { text: string }) {
  const blocks = parseBlocks(text)
  return (
    <div className="rich">
      {blocks.map((b, i) => {
        switch (b.kind) {
          case 'h':
            return <h3 key={i}>{renderInline(b.text)}</h3>
          case 'ul':
            return (
              <ul key={i}>
                {b.items.map((it, j) => <li key={j}>{renderInline(it)}</li>)}
              </ul>
            )
          case 'ol':
            return (
              <ol key={i}>
                {b.items.map((it, j) => <li key={j}>{renderInline(it)}</li>)}
              </ol>
            )
          case 'quote':
            return <blockquote key={i}>{renderInline(b.text)}</blockquote>
          case 'code':
            return <CodeBlock key={i} lang={b.lang} code={b.code} />
          case 'math':
            return <MathBlock key={i} tex={b.tex} />
          default:
            return (
              <p key={i}>
                {b.text.split('\n').map((ln, j, arr) => (
                  <Fragment key={j}>
                    {renderInline(ln)}
                    {j < arr.length - 1 && <br />}
                  </Fragment>
                ))}
              </p>
            )
        }
      })}
    </div>
  )
})
