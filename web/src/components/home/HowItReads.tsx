import { useId } from 'react'

import { classStyle, ORDER } from '../../lib/classification'
import { Badge } from '../Badge'

const STEPS = [
  {
    title: 'Every position, checked by Stockfish',
    body: 'Stockfish searches every position and compares the move played with the best one. A 40-move game takes about half a minute.',
  },
  {
    title: 'Every move, judged and explained',
    body: 'Each move gets a short headline and a longer explanation, and one of eleven judgements:',
    legend: true,
  },
  {
    title: 'Every move in the text is playable',
    body: 'A blue move like 21.Qxh7# plays its line on the board, one move at a time. Step through it with the arrow keys, then press Esc to return to the game.',
    example: '21.Qxh7#',
  },
]

/** The eleven judgements with their badges, in the order the app uses everywhere. */
export function ClassLegend() {
  return (
    <ul role="list" className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2">
      {ORDER.map(cls => (
        <li key={cls} className="flex items-center gap-2 text-ui text-ink">
          <Badge cls={cls} />
          {classStyle(cls).label}
        </li>
      ))}
    </ul>
  )
}

/** The cream "How it reads" band: three steps, the second with the class legend (spec §7.21). */
export function HowItReads() {
  const heading = useId()
  return (
    <section id="how-it-reads" aria-labelledby={heading} className="home-section on-color -mx-4 mt-24 bg-cream px-6 py-8 md:mx-0 md:rounded-lg md:p-12">
      <h2 id={heading} className="sr-only">
        How it reads
      </h2>
      <ol role="list" className="grid gap-8 lg:grid-cols-3 lg:gap-12">
        {STEPS.map((step, i) => (
          <li key={step.title}>
            <p className="text-ui font-medium text-muted" aria-hidden="true">
              {i + 1}
            </p>
            <h3 className="mt-2 text-title-md text-ink">{step.title}</h3>
            <p className="mt-2 text-ui-relaxed text-body">
              {step.example ? <ExampleText text={step.body} example={step.example} /> : step.body}
            </p>
            {step.legend && <ClassLegend />}
          </li>
        ))}
      </ol>
    </section>
  )
}

/** The sentence with its example move drawn like a link (it is not one here: it only shows what a blue move looks like). */
function ExampleText({ text, example }: { text: string; example: string }) {
  const [before, after] = text.split(example)
  return (
    <>
      {before}
      <span className="font-medium whitespace-nowrap text-link underline decoration-link/40 decoration-1 underline-offset-[3px]">{example}</span>
      {after}
    </>
  )
}
