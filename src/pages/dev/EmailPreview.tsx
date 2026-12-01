/**
 * Dev-only preview of transactional emails (HTML + plain text), rendered by the
 * same backend templates the real sends use. Nothing is sent. Not linked in nav.
 * Route: /dev/emails  (Vite dev builds only; API 404s when ENV=production)
 * Temporary: remove before shipping to production.
 */
import { useEffect, useState } from 'react'
import { get } from '../../lib/api'

type PreviewItem = { id: string; label: string }
type Preview = { subject: string; html: string; text: string }
type View = 'html' | 'text'

const WIDTHS = { desktop: 640, mobile: 375 } as const
type Width = keyof typeof WIDTHS

function Toggle<T extends string>({ value, options, onChange }: {
  value: T
  options: { value: T; label: string }[]
  onChange: (v: T) => void
}) {
  return (
    <div className="inline-flex border border-[var(--frame-line)]">
      {options.map(o => (
        <button
          key={o.value}
          type="button"
          onClick={() => onChange(o.value)}
          aria-pressed={value === o.value}
          className={`px-3 py-1 font-mono text-[11px] uppercase tracking-[0.06em] ${
            value === o.value ? 'bg-[var(--ink)] text-[var(--surface)]' : 'text-subtle hover:text-fg'
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export default function EmailPreview() {
  const [items, setItems] = useState<PreviewItem[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [view, setView] = useState<View>('html')
  const [width, setWidth] = useState<Width>('desktop')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    get('/dev/email-previews')
      .then((list: PreviewItem[]) => {
        setItems(list)
        setSelected(list[0]?.id ?? null)
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  useEffect(() => {
    if (!selected) return
    let stale = false
    setPreview(null)
    get(`/dev/email-previews/${encodeURIComponent(selected)}`)
      .then((p: Preview) => { if (!stale) setPreview(p) })
      .catch((e: Error) => { if (!stale) setError(e.message) })
    return () => { stale = true }
  }, [selected])

  return (
    <div className="min-h-screen bg-bg text-fg px-4 py-8 md:px-10">
      <h1 className="text-[22px] font-semibold tracking-[-0.02em] mb-1">Email previews</h1>
      <p className="text-subtle text-sm mb-8">Sample data, rendered by the backend templates. Nothing is sent.</p>

      {error && <p role="alert" className="text-sm mb-6 text-[var(--danger)]">{error}</p>}

      <div className="flex flex-col md:flex-row gap-8">
        <nav className="md:w-56 shrink-0 flex md:flex-col gap-1">
          {items.map(i => (
            <button
              key={i.id}
              type="button"
              onClick={() => setSelected(i.id)}
              aria-current={selected === i.id ? 'true' : undefined}
              className={`text-left px-3 py-2 text-sm border-l-2 ${
                selected === i.id ? 'border-[var(--ink)] font-medium' : 'border-transparent text-subtle hover:text-fg'
              }`}
            >
              {i.label}
            </button>
          ))}
        </nav>

        <section className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-3 mb-4">
            <Toggle<View>
              value={view}
              onChange={setView}
              options={[{ value: 'html', label: 'HTML' }, { value: 'text', label: 'Plain text' }]}
            />
            {view === 'html' && (
              <Toggle<Width>
                value={width}
                onChange={setWidth}
                options={[
                  { value: 'desktop', label: `Desktop ${WIDTHS.desktop}` },
                  { value: 'mobile', label: `Mobile ${WIDTHS.mobile}` },
                ]}
              />
            )}
          </div>

          {preview && (
            <>
              <div className="mb-4 font-mono text-[12px]">
                <span className="text-subtle uppercase tracking-[0.06em] mr-2">Subject</span>
                {preview.subject}
              </div>
              {view === 'html' ? (
                <iframe
                  title={`${selected} HTML preview`}
                  sandbox=""
                  srcDoc={preview.html}
                  className="block border border-[var(--frame-line)] bg-white max-w-full"
                  style={{ width: WIDTHS[width], height: 720 }}
                />
              ) : (
                <pre className="border border-[var(--frame-line)] bg-surface p-6 text-[13px] whitespace-pre-wrap max-w-[640px]">
                  {preview.text}
                </pre>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  )
}
