import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'

import { classStyle, ICON_PATHS, isNotable } from '../lib/classification'
import { evalAfter } from '../lib/format'
import type { MoveReport, MoveSkeleton } from '../types'

export interface EvalGraphProps {
  skeleton: MoveSkeleton[]
  moves: (MoveReport | undefined)[]
  /** The game ply the cursor sits on (it stays there during a line preview). */
  ply: number
  /** Plies (1-based) of the key moments: they get the larger marker and a move number on the axis. */
  keyPlies: number[]
  /** How many moves are analysed (plies 1..frontier have data). Everything after is the pending region. */
  frontier: number
  /** Ref of the move being analysed, e.g. "12...O-O": labels the pending region when it is wide enough. */
  analysingRef?: string
  /** Plot height in px (88 by default; 96 on tablet). The axis row adds 16. */
  height?: number
  /** Called, at most once per frame, with the nearest ply while the graph is pressed or dragged, and once
   * for each key press. Pending plies can be selected too. */
  onSelect: (ply: number) => void
  /** The selection is final: the pointer was released, or a key moved the slider. Announce here, not in `onSelect`. */
  onScrubEnd?: (ply: number) => void
  className?: string
}

const PAD_X = 10 // data starts and ends this far inside the frame, so end markers fit
const AXIS_H = 16
const FRAME_R = 6
const MIN_LABEL_REGION = 140
const MIN_AXIS_GAP = 20

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))

/** White's winning chances over the game, as a slider: Black's share is ink, White's share the canvas area under
 * the curve. Press or drag to scrub to the nearest ply, or use the arrow, Page and Home/End keys. There is no
 * hover state; while the pointer is down a small readout names the move under it. Notable moves carry a class
 * glyph marker, key moments a larger one. */
export function EvalGraph({
  skeleton,
  moves,
  ply,
  keyPlies,
  frontier,
  analysingRef,
  height = 88,
  onSelect,
  onScrubEnd,
  className,
}: EvalGraphProps) {
  const box = useRef<HTMLDivElement>(null)
  const clipId = useId()
  const [width, setWidth] = useState(0)
  const [pressed, setPressed] = useState<number | null>(null)

  useEffect(() => {
    const el = box.current
    if (!el) return
    const observer = new ResizeObserver(entries => setWidth(entries[0].contentRect.width))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const total = skeleton.length
  const plotW = Math.max(0, width - PAD_X * 2)
  const x = useCallback((p: number) => PAD_X + (total ? (p / total) * plotW : 0), [total, plotW])
  const y = useCallback((win: number) => (1 - win / 100) * height, [height])

  // White's win% at each analysed ply (ply 0 = start position).
  const points = useMemo(() => {
    const out: { ply: number; win: number }[] = []
    const first = moves[0]
    if (!first) return out
    out.push({ ply: 0, win: first.win_percent_before ?? 50 })
    for (let i = 0; i < Math.min(frontier, moves.length); i++) {
      const m = moves[i]
      if (!m) break
      out.push({ ply: i + 1, win: m.win_percent_after })
    }
    return out
  }, [moves, frontier])
  const analysed = points.length ? points[points.length - 1].ply : 0

  const area = useMemo(() => {
    if (!width || points.length < 2) return null
    const first = points[0]
    const last = points[points.length - 1]
    const curve = points.map(p => `L${x(p.ply).toFixed(1)},${y(p.win).toFixed(1)}`).join('')
    // Flat to the frame edges, so the 10px padding is never empty.
    return `M0,${height}L0,${y(first.win).toFixed(1)}${curve}L${width},${y(last.win).toFixed(1)}L${width},${height}Z`
  }, [points, width, height, x, y])

  const markers = useMemo(() => {
    const key = new Set(keyPlies)
    const plain: Marker[] = []
    const keys: Marker[] = []
    let current: Marker | null = null
    for (let i = 0; i < Math.min(analysed, moves.length); i++) {
      const m = moves[i]
      const p = i + 1
      if (!m) continue
      const isKey = key.has(p)
      if (!isKey && !isNotable(m.classification)) continue
      const marker: Marker = { ply: p, cls: m.classification, win: m.win_percent_after, r: isKey ? 9 : 7, key: isKey }
      if (p === ply) current = marker
      else (isKey ? keys : plain).push(marker)
    }
    return { plain, keys, current }
  }, [moves, keyPlies, analysed, ply])

  const axis = useMemo(() => {
    const out: { ply: number; x: number }[] = []
    let lastX = -Infinity
    for (const p of [...keyPlies].sort((a, b) => a - b)) {
      if (p < 1 || p > total) continue
      const px = x(p)
      if (px - lastX < MIN_AXIS_GAP) continue
      out.push({ ply: p, x: px })
      lastX = px
    }
    return out
  }, [keyPlies, total, x])

  // --- scrubbing: pointer events are coalesced to one onSelect per frame ---------------------------------------
  const onSelectRef = useRef(onSelect)
  const onScrubEndRef = useRef(onScrubEnd)
  useEffect(() => {
    onSelectRef.current = onSelect
    onScrubEndRef.current = onScrubEnd
  })
  const frame = useRef(0)
  const wanted = useRef<number | null>(null) // the ply to deliver on the next frame
  const sent = useRef<number | null>(null) // the last ply delivered during this press
  const last = useRef(0) // the ply under the pointer at its latest event

  const flush = useCallback(() => {
    frame.current = 0
    const p = wanted.current
    if (p !== null && p !== sent.current) {
      sent.current = p
      onSelectRef.current(p)
    }
  }, [])
  const request = useCallback(
    (p: number) => {
      wanted.current = p
      if (!frame.current) frame.current = requestAnimationFrame(flush)
    },
    [flush],
  )
  useEffect(() => () => cancelAnimationFrame(frame.current), [])

  const plyAt = (clientX: number) => {
    const rect = box.current?.getBoundingClientRect()
    if (!rect || !total || plotW <= 0) return 0
    return clamp(Math.round(((clientX - rect.left - PAD_X) / plotW) * total), 0, total)
  }

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return
    e.currentTarget.setPointerCapture(e.pointerId)
    sent.current = null
    const p = plyAt(e.clientX)
    last.current = p
    setPressed(p)
    request(p)
  }
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (pressed === null) return
    const p = plyAt(e.clientX)
    last.current = p
    setPressed(p)
    request(p)
  }
  const onPointerEnd = (e: PointerEvent<HTMLDivElement>) => {
    if (pressed === null) return
    // A cancelled pointer (the browser took over to scroll) has no reliable position: keep the last one.
    const p = e.type === 'pointerup' ? plyAt(e.clientX) : last.current
    wanted.current = p
    cancelAnimationFrame(frame.current)
    flush()
    wanted.current = null
    setPressed(null)
    if (e.type === 'pointerup') onScrubEndRef.current?.(p)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return
    const step: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, PageUp: 10, PageDown: -10 }
    let next: number
    if (e.key === 'Home') next = 0
    else if (e.key === 'End') next = total
    else if (e.key in step) next = ply + step[e.key]
    else return
    e.preventDefault()
    e.stopPropagation() // the slider owns these keys; the global handler must not step a second time
    next = clamp(next, 0, total)
    onSelect(next)
    onScrubEnd?.(next)
  }

  // --- readout ----------------------------------------------------------------------------------------------
  const describe = (p: number) => {
    const m = p > 0 ? moves[p - 1] : undefined
    const sk = p > 0 ? skeleton[p - 1] : undefined
    if (p === 0) return { text: 'Start position', value: 'Start position' }
    if (!m) return { text: `${sk?.ref ?? p} · not analysed yet`, value: `${sk?.ref ?? `Move ${p}`}, not analysed yet` }
    const ev = evalAfter(m)
    return {
      text: `${m.ref}${m.symbol} · ${ev}`,
      value: `${m.ref}, ${classStyle(m.classification, m.label).label}, eval ${ev}`,
    }
  }
  const valueText = describe(ply).value
  const readout = pressed !== null ? describe(pressed).text : ''
  const chip = useRef<HTMLDivElement>(null)
  const [chipW, setChipW] = useState(0)
  useLayoutEffect(() => {
    if (chip.current) setChipW(chip.current.offsetWidth)
  }, [readout])

  const pendingX = analysed > 0 ? x(analysed) : 0
  const showPending = total > 0 && analysed < total
  const cur = markers.current
  const dotPoint = cur ? undefined : points.find(p => p.ply === ply)

  return (
    <div
      ref={box}
      className={`relative block touch-pan-y select-none cursor-pointer focus-visible:outline-offset-3 ${className ?? ''}`}
      style={{ height: height + AXIS_H }}
      tabIndex={0}
      role="slider"
      aria-label="Winning chances, move by move"
      aria-valuemin={0}
      aria-valuemax={total}
      aria-valuenow={ply}
      aria-valuetext={valueText}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerEnd}
      onPointerCancel={onPointerEnd}
      onKeyDown={onKeyDown}
    >
      {width > 0 && (
        <svg width={width} height={height + AXIS_H} className="block overflow-visible" aria-hidden="true">
          <defs>
            <clipPath id={clipId}>
              <rect x={0.5} y={0.5} width={width - 1} height={height - 1} rx={FRAME_R} />
            </clipPath>
          </defs>
          <g clipPath={`url(#${clipId})`}>
            <rect x={0} y={0} width={width} height={height} className="fill-ink" />
            {area && <path d={area} className="fill-canvas" />}
            <line x1={0} x2={width} y1={y(50)} y2={y(50)} className="stroke-border-strong" strokeWidth={1} strokeDasharray="3 3" />
            {showPending && (
              <>
                <rect x={pendingX} y={0} width={Math.max(0, width - pendingX)} height={height} className="fill-surface-soft" />
                {analysed > 0 && (
                  <line x1={pendingX} x2={pendingX} y1={0} y2={height} className="stroke-border-strong" strokeWidth={1} strokeDasharray="3 3" />
                )}
                {analysingRef && width - pendingX >= MIN_LABEL_REGION && (
                  <text
                    x={(pendingX + width) / 2}
                    y={height / 2}
                    textAnchor="middle"
                    dominantBaseline="central"
                    className="fill-muted text-small"
                  >
                    {`Analysing ${analysingRef}`}
                  </text>
                )}
              </>
            )}
            <line x1={x(ply)} x2={x(ply)} y1={0} y2={height} className="stroke-white" strokeWidth={4} />
            <line x1={x(ply)} x2={x(ply)} y1={0} y2={height} className="stroke-ink" strokeWidth={2} />
          </g>
          <rect x={0.5} y={0.5} width={width - 1} height={height - 1} rx={FRAME_R} className="fill-none stroke-hairline" strokeWidth={1} />

          {markers.plain.map(m => (
            <GraphMarker key={m.ply} m={m} cx={x(m.ply)} cy={markerY(y(m.win), m.r, height)} />
          ))}
          {markers.keys.map(m => (
            <GraphMarker key={m.ply} m={m} cx={x(m.ply)} cy={markerY(y(m.win), m.r, height)} />
          ))}
          {cur && <GraphMarker m={cur} cx={x(cur.ply)} cy={markerY(y(cur.win), cur.r, height)} current />}
          {dotPoint && <circle cx={x(ply)} cy={y(dotPoint.win)} r={4.5} className="fill-white stroke-ink" strokeWidth={2} />}

          {axis.map(a => (
            <text key={a.ply} x={a.x} y={height + AXIS_H / 2 + 0.5} textAnchor="middle" dominantBaseline="central" className="fill-muted text-small tabular-nums">
              {Math.ceil(a.ply / 2)}
            </text>
          ))}
        </svg>
      )}
      {pressed !== null && width > 0 && (
        <div
          ref={chip}
          aria-hidden="true"
          className="pointer-events-none absolute top-1 h-5 whitespace-nowrap rounded-sm border border-hairline bg-canvas px-2 tabular-nums text-ink"
          style={{
            left: clamp(x(pressed) - chipW / 2, 0, Math.max(0, width - chipW)),
            font: '500 12px/18px var(--font-sans)',
            visibility: chipW ? 'visible' : 'hidden',
          }}
        >
          {readout}
        </div>
      )}
    </div>
  )
}

interface Marker {
  ply: number
  cls: string
  win: number
  r: number
  key: boolean
}

/** A marker's centre stays inside the plot, so its disc is never cut by the frame. */
const markerY = (cy: number, r: number, plotH: number) => clamp(cy, r + 1, plotH - r - 1)

function GraphMarker({ m, cx, cy, current }: { m: Marker; cx: number; cy: number; current?: boolean }) {
  const s = classStyle(m.cls)
  const stroke = s.ring?.color ?? '#ffffff'
  const strokeW = s.ring?.width ?? 1.5
  const fontSize = m.key ? 9 : s.glyph.length > 1 ? 7 : 8
  const scale = (m.r * 2 * 0.62) / 24
  return (
    <g pointerEvents="none">
      {current && <circle cx={cx} cy={cy} r={m.r + 1.75} fill="none" className="stroke-ink" strokeWidth={2} />}
      <circle cx={cx} cy={cy} r={m.r} fill={s.bg} stroke={stroke} strokeWidth={strokeW} />
      {s.icon ? (
        <g
          transform={`translate(${cx} ${cy}) scale(${scale}) translate(-12 -12)`}
          dangerouslySetInnerHTML={{ __html: ICON_PATHS[s.icon](s.fg) }}
        />
      ) : (
        <text
          x={cx}
          y={cy + 0.5}
          textAnchor="middle"
          dominantBaseline="central"
          fill={s.fg}
          fontSize={fontSize}
          fontWeight={700}
          letterSpacing="-0.04em"
        >
          {s.glyph}
        </text>
      )}
    </g>
  )
}
