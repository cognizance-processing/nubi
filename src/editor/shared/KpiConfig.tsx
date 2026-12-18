/**
 * shared/KpiConfig.jsx — KPI and Metric widget configuration panel.
 * Shared editor primitives (used by DashboardEditor).
 *
 * Props:
 *   widget    object    — spec widget (type='kpi' or type='metric')
 *   onChange  (w)=>void — full widget update callback
 */

import { Database, TrendingUp, Gauge, Shapes } from 'lucide-react'
import { inputCls, selectCls, FieldLabel, Section, ToggleRow, ColumnSelect, ColorField } from './inspectorPrimitives.jsx'
import { useColumnIntrospection } from './useInspectorData.js'
import { IconPicker } from './IconPicker.jsx'
import { parseNumberInput } from './numberInput.js'

export function KpiConfig({ widget, onChange, namedParams = undefined }) {
  const { columns, introspecting } = useColumnIntrospection(widget.query_id, namedParams)
  const enc = widget.encoding ?? {}
  const props = widget.props ?? {}
  const style = widget.style ?? {}
  const setEncoding = (key, val) => onChange({ ...widget, encoding: { ...enc, [key]: val } })
  const setProps = (key, val) => onChange({ ...widget, props: { ...props, [key]: val } })
  const deltaFormat = props.deltaFormat || 'percent'

  // Accent color lives on props.accentColor (falls back to style.color at render
  // time); the picker writes props.accentColor so it's independent of the card's
  // overall text color.
  const accent = props.accentColor ?? (typeof style.color === 'string' ? style.color : '') ?? ''

  // Progress bar: props.progress = { segments, target }. `target` is the value
  // at a full bar (100 for a 0–100 metric, 1 for a 0–1 fraction). Toggling on
  // seeds a sensible default keyed to the chosen format.
  const progress = props.progress
  const setProgressEnabled = (on) => {
    if (on) {
      const target = props.format === 'percent' ? 1 : 100
      setProps('progress', { segments: 10, target })
    } else {
      setProps('progress', undefined)
    }
  }
  const setProgressField = (key, val) => setProps('progress', { ...(progress ?? { segments: 10, target: 100 }), [key]: val })

  return (
    <div className="space-y-3">
      <Section title="Data" icon={Database}>
        {introspecting && <p className="text-xs text-muted animate-pulse">Introspecting columns…</p>}
        <ColumnSelect label="Value column" value={enc.value} onChange={v => setEncoding('value', v)} columns={columns} />
        <div>
          <FieldLabel>Label</FieldLabel>
          <input type="text" className={inputCls} value={props.label ?? ''} placeholder="e.g. Total revenue"
            onChange={e => setProps('label', e.target.value)} />
        </div>
        <div>
          <FieldLabel>Format</FieldLabel>
          <select className={selectCls} value={props.format ?? 'number'} onChange={e => setProps('format', e.target.value)}>
            <option value="number">number — compact (1.2K, 3.4M)</option>
            <option value="comma">comma — full digits (1,234)</option>
            <option value="integer">integer</option>
            <option value="percent">percent — from a 0–1 fraction</option>
            <option value="percent100">percent100 — already 0–100</option>
            <option value="currency">currency</option>
          </select>
        </div>
        <div className="flex gap-1.5">
          <div className="flex-1">
            <FieldLabel>Prefix</FieldLabel>
            <input type="text" className={inputCls} placeholder="e.g. R"
              value={props.prefix ?? ''} onChange={e => setProps('prefix', e.target.value || undefined)} />
          </div>
          <div className="flex-1">
            <FieldLabel>Suffix</FieldLabel>
            <input type="text" className={inputCls} placeholder="e.g. %"
              value={props.suffix ?? ''} onChange={e => setProps('suffix', e.target.value || undefined)} />
          </div>
          <div className="w-20">
            <FieldLabel>Decimals</FieldLabel>
            <input type="number" min={0} max={6} className={inputCls} placeholder="auto"
              value={props.decimals ?? ''}
              onChange={e => setProps('decimals', e.target.value === '' ? undefined : Math.max(0, parseInt(e.target.value, 10) || 0))} />
          </div>
        </div>
        <div>
          <FieldLabel>Label position</FieldLabel>
          <select
            className={selectCls}
            value={props.labelPosition === 'top' ? 'top' : 'bottom'}
            onChange={e => setProps('labelPosition', e.target.value === 'top' ? 'top' : undefined)}
          >
            <option value="bottom">Below value</option>
            <option value="top">Above value (eyebrow)</option>
          </select>
        </div>
      </Section>

      <Section title="Icon" defaultOpen={false} icon={Shapes}>
        <IconPicker value={props.icon} onChange={v => setProps('icon', v)} />
        <p className="text-[10px] text-muted/70">A duotone badge above the value, tinted with the accent color. Pairs well with the Glass card style.</p>
      </Section>

      <Section title="Delta & sparkline" defaultOpen={false} icon={TrendingUp}>
        <ColumnSelect label="Comparison column" value={enc.compare} onChange={v => setEncoding('compare', v)} columns={columns} optional />
        {enc.compare && (
          <div>
            <FieldLabel>Delta format</FieldLabel>
            <div className="flex h-8 rounded-lg border border-border overflow-hidden">
              {['percent', 'absolute'].map(f => (
                <button key={f} onClick={() => setProps('deltaFormat', f)}
                  className={`flex-1 text-[11px] font-medium capitalize transition-colors ${deltaFormat === f ? 'bg-[var(--ink)] text-[var(--ink-fg)]' : 'bg-surface text-muted hover:text-fg'}`}>
                  {f}
                </button>
              ))}
            </div>
          </div>
        )}
        {enc.compare && (
          <div>
            <FieldLabel>Delta style</FieldLabel>
            <div className="flex h-8 rounded-lg border border-border overflow-hidden">
              {[['inline', 'Inline'], ['triangle', 'Triangle']].map(([v, lbl]) => (
                <button key={v} onClick={() => setProps('deltaStyle', v === 'inline' ? undefined : v)}
                  className={`flex-1 text-[11px] font-medium transition-colors ${(props.deltaStyle ?? 'inline') === v ? 'bg-[var(--ink)] text-[var(--ink-fg)]' : 'bg-surface text-muted hover:text-fg'}`}>
                  {lbl}
                </button>
              ))}
            </div>
            {props.deltaStyle === 'triangle' ? (
              <div className="mt-2">
                <FieldLabel>Label size</FieldLabel>
                <input type="number" min={8} max={32} className={inputCls} placeholder="auto"
                  value={props.labelSize ?? ''}
                  onChange={e => setProps('labelSize', parseNumberInput(e.target.value))} />
              </div>
            ) : (
              <div className="mt-2 space-y-2">
                <div>
                  <FieldLabel>Delta badge background</FieldLabel>
                  <ColorField value={props.deltaBackground} placeholder="none"
                    onChange={v => setProps('deltaBackground', v || undefined)} />
                </div>
                <div>
                  <FieldLabel>Delta badge text</FieldLabel>
                  <ColorField value={props.deltaColor} placeholder="green or red by direction"
                    onChange={v => setProps('deltaColor', v || undefined)} />
                </div>
              </div>
            )}
          </div>
        )}
        <ColumnSelect label="Sparkline column" value={enc.spark} onChange={v => setEncoding('spark', v)} columns={columns} optional />
        {enc.spark && (
          <>
            <div>
              <FieldLabel>Sparkline shape</FieldLabel>
              <div className="flex h-8 rounded-lg border border-border overflow-hidden">
                {[['line', 'Line'], ['bar', 'Bars']].map(([v, lbl]) => (
                  <button key={v} onClick={() => setProps('sparkType', v === 'line' ? undefined : v)}
                    className={`flex-1 text-[11px] font-medium transition-colors ${(props.sparkType ?? 'line') === v ? 'bg-[var(--ink)] text-[var(--ink-fg)]' : 'bg-surface text-muted hover:text-fg'}`}>
                    {lbl}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <FieldLabel>Sparkline colour</FieldLabel>
              <ColorField
                value={props.sparkColor}
                onChange={v => setProps('sparkColor', v)}
                placeholder="follows the accent colour"
              />
            </div>
            {(props.sparkType ?? 'line') === 'line' && (
              <>
                <ToggleRow label="Fill under the line"
                  checked={props.sparkFilled !== false}
                  onChange={v => setProps('sparkFilled', v ? undefined : false)} />
                <ToggleRow label="Smooth curve"
                  checked={props.sparkSmooth !== false}
                  onChange={v => setProps('sparkSmooth', v ? undefined : false)} />
              </>
            )}
          </>
        )}
      </Section>

      <Section title="Progress & accent" defaultOpen={false} icon={Gauge}>
        <div>
          <FieldLabel>Accent color</FieldLabel>
          <ColorField
            value={accent}
            onChange={v => setProps('accentColor', v)}
            placeholder="inherit (theme default)"
          />
          <p className="text-[10px] text-muted/70 mt-1">Tints the headline number and progress bar. Leave blank to inherit the card text color.</p>
        </div>

        <ToggleRow
          label="Progress bar"
          hint="Segmented bar showing value ÷ target"
          checked={!!progress}
          onChange={setProgressEnabled}
        />
        {progress && (
          <div>
            <FieldLabel>Style</FieldLabel>
            <div className="flex h-8 rounded-lg border border-border overflow-hidden">
              {[['segments', 'Segments'], ['bar', 'Continuous']].map(([v, lbl]) => (
                <button key={v} onClick={() => setProgressField('style', v === 'bar' ? 'bar' : undefined)}
                  className={`flex-1 text-[11px] font-medium transition-colors ${(progress.style === 'bar' ? 'bar' : 'segments') === v ? 'bg-[var(--ink)] text-[var(--ink-fg)]' : 'bg-surface text-muted hover:text-fg'}`}>
                  {lbl}
                </button>
              ))}
            </div>
          </div>
        )}
        {progress && (
          <div className="flex gap-1.5">
            <div className="flex-1">
              <FieldLabel>Target (100% fill)</FieldLabel>
              <input type="number" className={inputCls} placeholder="100"
                value={progress.target ?? ''}
                onChange={e => setProgressField('target', e.target.value === '' ? undefined : parseFloat(e.target.value))} />
            </div>
            {progress.style !== 'bar' && (
              <div className="flex-1">
                <FieldLabel>Segments</FieldLabel>
                <input type="number" min={2} max={40} className={inputCls} placeholder="10"
                  value={progress.segments ?? ''}
                  onChange={e => setProgressField('segments', parseNumberInput(e.target.value, { integer: true, min: 1 }))} />
              </div>
            )}
          </div>
        )}
        {progress && (
          <p className="text-[10px] text-muted/70">Target = the value at a full bar. Use 100 for a 0–100 metric, or 1 for a 0–1 fraction.</p>
        )}
      </Section>
    </div>
  )
}
