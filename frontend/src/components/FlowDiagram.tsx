import { memo } from 'react'

interface FlowDiagramProps {
  /** Ordered steps, already split from a "A -> B -> C" spec. */
  nodes: string[]
  accent: string
  label: string
}

const NODE_W = 176
const NODE_H = 66
const GAP_X = 44
const GAP_Y = 46
const PAD = 14

function wrap(text: string, max = 18): string[] {
  const words = text.split(/\s+/)
  const lines: string[] = []
  let cur = ''
  for (const w of words) {
    if ((cur + ' ' + w).trim().length > max && cur) {
      lines.push(cur)
      cur = w
    } else {
      cur = (cur + ' ' + w).trim()
    }
  }
  if (cur) lines.push(cur)
  return lines.slice(0, 3)
}

/**
 * Sequential process diagram. Each step fades in, then the arrow to the next
 * step draws, so the order of events is shown in the order it happens.
 */
export const FlowDiagram = memo(function FlowDiagram({ nodes, accent, label }: FlowDiagramProps) {
  const cols = nodes.length <= 4 ? nodes.length : 3
  const rows = Math.ceil(nodes.length / cols)
  const width = PAD * 2 + cols * NODE_W + (cols - 1) * GAP_X
  const height = PAD * 2 + rows * NODE_H + (rows - 1) * GAP_Y

  const pos = nodes.map((_, i) => ({
    x: PAD + (i % cols) * (NODE_W + GAP_X),
    y: PAD + Math.floor(i / cols) * (NODE_H + GAP_Y),
  }))

  const description = `${label}: ${nodes.join(', then ')}`
  const markerId = `arrow-${accent.replace('#', '')}`

  return (
    <div className="flow">
      <div className="flow-label" style={{ color: accent }}>{label}</div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={description}>
        <defs>
          <marker id={markerId} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10 z" fill={accent} />
          </marker>
        </defs>

        {nodes.slice(1).map((_, i) => {
          const a = pos[i]
          const b = pos[i + 1]
          const sameRow = a.y === b.y
          const d = sameRow
            ? `M${a.x + NODE_W} ${a.y + NODE_H / 2} L${b.x - 3} ${b.y + NODE_H / 2}`
            : `M${a.x + NODE_W / 2} ${a.y + NODE_H} V${a.y + NODE_H + GAP_Y / 2} H${b.x + NODE_W / 2} V${b.y - 3}`
          return (
            <path
              key={`e${i}`}
              className="flow-edge"
              d={d}
              fill="none"
              stroke={accent}
              strokeWidth={2.2}
              strokeLinecap="round"
              strokeLinejoin="round"
              markerEnd={`url(#${markerId})`}
              pathLength={100}
              style={{ animationDelay: `${i * 0.35 + 0.3}s` }}
            />
          )
        })}

        {nodes.map((n, i) => {
          const lines = wrap(n)
          const lineH = 17
          const startY = pos[i].y + NODE_H / 2 - ((lines.length - 1) * lineH) / 2 + 5
          return (
            <g key={i} className="flow-node" style={{ animationDelay: `${i * 0.35}s` }}>
              <rect x={pos[i].x} y={pos[i].y} width={NODE_W} height={NODE_H} rx={10} fill="#fffefa" stroke={accent} strokeWidth={2} />
              <circle cx={pos[i].x + 14} cy={pos[i].y + 14} r={9} fill={accent} />
              <text x={pos[i].x + 14} y={pos[i].y + 18} textAnchor="middle" fontSize={11} fontWeight={700} fill="#fff" fontFamily="inherit">
                {i + 1}
              </text>
              {lines.map((ln, li) => (
                <text
                  key={li}
                  x={pos[i].x + NODE_W / 2}
                  y={startY + li * lineH}
                  textAnchor="middle"
                  fontSize={15}
                  fill="#231f33"
                  style={{ fontFamily: 'var(--font-board)' }}
                >
                  {ln}
                </text>
              ))}
            </g>
          )
        })}
      </svg>
    </div>
  )
})
