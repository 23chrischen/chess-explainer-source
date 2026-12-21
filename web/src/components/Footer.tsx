export interface FooterProps {
  /** The server's version, when there is one ("0.1.0"). */
  version?: string
  /** The analysis server is run for other people, so games leave this computer. */
  hosted?: boolean
  /** The server predicts human moves with Maia-3, which is AGPL-3: offer its source. */
  maia3?: boolean
}

/** The Maia-3 code's source: the server's bridge, or what browser mode runs it with (browserAssets.ts). */
const MAIA3_SOURCE = import.meta.env.VITE_ANALYSIS === 'browser' ? 'browser/maia/source.txt' : '/source/maia3_bridge.py'

/** Where the site's source is published (VITE_SOURCE_URL): the GPL asks a site that ships Stockfish to offer it. */
const SOURCE_URL: string | undefined = import.meta.env.VITE_SOURCE_URL || undefined

/** The foot of the Home page (spec §7.21): name and version, the disclaimer, and the privacy line. */
export function Footer({ version, hosted, maia3 }: FooterProps) {
  return (
    <footer className="mt-24 border-t border-hairline">
      <div className="mx-auto flex w-full max-w-[1376px] flex-col gap-2 px-4 py-8 text-ui text-muted md:flex-row md:flex-wrap md:gap-x-6 md:px-8 md:py-12 lg:px-12">
        <p>Chess Explainer{version ? ` ${version}` : ''}</p>
        <p>Explanations are generated from engine analysis; they are not a substitute for a coach.</p>
        {maia3 && (
          <p>
            Human moves predicted by{' '}
            <a className="underline" href="https://github.com/CSSLab/maia3" target="_blank" rel="noreferrer">
              Maia-3
            </a>{' '}
            (AGPL-3,{' '}
            <a className="underline" href={MAIA3_SOURCE} target="_blank" rel="noreferrer">
              source
            </a>
            ).
          </p>
        )}
        {SOURCE_URL && (
          <p>
            Free software under the GPL-3.0:{' '}
            <a className="underline" href={SOURCE_URL} target="_blank" rel="noreferrer">
              source code
            </a>
            .
          </p>
        )}
        <p className="xl:ml-auto">
          {hosted ? "Games you analyse are sent to this server and are not stored." : "Your games stay on this computer."}
        </p>
      </div>
    </footer>
  )
}
