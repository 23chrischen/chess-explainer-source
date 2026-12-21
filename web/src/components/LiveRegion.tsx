/** The one polite live region (spec §11): visually hidden, read as a whole. Feed it `useAnnouncer().message`; it is
 * rendered once, near the top of the Review page, and never inside the explanation card or the panel. */
export function LiveRegion({ message }: { message: string }) {
  return (
    <div aria-live="polite" aria-atomic="true" role="status" className="sr-only">
      {message}
    </div>
  )
}
