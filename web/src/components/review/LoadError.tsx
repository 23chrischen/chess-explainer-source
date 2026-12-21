export interface LoadErrorProps {
  /** Back to Home. */
  onHome: () => void
  /** Overrides the default explanation. */
  message?: string
}

/** A report that cannot be opened (a classic that failed to load, a recent game that is gone, a file with no moves),
 * in place of the panel (spec §7.23). */
export function LoadError({ onHome, message = 'It may be from a newer version of Chess Explainer, or the file is damaged.' }: LoadErrorProps) {
  return (
    <section role="alert" aria-labelledby="load-error-title" className="mx-auto w-full max-w-[560px] px-4 py-16 md:py-24">
      <h1 id="load-error-title" className="text-title-lg text-ink">
        Couldn't open this report
      </h1>
      <p className="mt-2 text-reading text-body text-pretty">{message}</p>
      <button type="button" className="btn btn-primary mt-8" onClick={onHome}>
        Back to home
      </button>
    </section>
  )
}
