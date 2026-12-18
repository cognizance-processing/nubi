// Colour validation for server-side renders. Widget colours are written into
// SVG attributes, so anything that is not a plain colour value is dropped.
const COLOR_RE = /^(#[0-9a-f]{3,4}|#[0-9a-f]{6}|#[0-9a-f]{8}|(rgb|hsl)a?\([\d\s.,%/a-z-]{1,60}\)|[a-z]{3,24})$/i
const NOT_A_COLOR = /^(url|expression|var|attr|image|element|calc)$/i

/** The colour unchanged when it is a plain colour value, otherwise undefined. */
export function safeColor(value) {
  if (typeof value !== 'string') return undefined
  const v = value.trim()
  if (!COLOR_RE.test(v) || NOT_A_COLOR.test(v)) return undefined
  return v
}

/**
 * A `#rgb` / `#rrggbb` colour as `rgba(r,g,b,alpha)`, or the fallback for any
 * other value (named, rgb()/hsl(), hex with its own alpha, invalid).
 */
export function hexWithAlpha(color, alpha, fallback) {
  const c = safeColor(color)
  const m = c && /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(c)
  if (!m) return fallback
  const h = m[1].length === 3 ? m[1].replace(/./g, (d) => d + d) : m[1]
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16))
  return `rgba(${r},${g},${b},${alpha})`
}

/** The valid entries of a palette, or the fallback when none are. */
export function safePalette(palette, fallback) {
  if (!Array.isArray(palette)) return fallback
  const ok = palette.map(safeColor).filter(Boolean)
  return ok.length ? ok : fallback
}
