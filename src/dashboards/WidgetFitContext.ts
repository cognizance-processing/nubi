/**
 * WidgetFitContext — how a widget tells the board grid the height its content
 * needs (see grid/reflow.ts). Only the read-only board renderer provides it, so
 * a widget outside that grid (editor canvas, drawer) keeps filling its box.
 */

import { createContext } from 'react'

/**
 * Report the pixel height a widget's card needs; null drops the report (saved
 * height again). grow false: the card may shrink to that height but never gets
 * taller than its saved height (default true: it takes the height either way).
 */
export type ReportFitHeight = (widgetId: string, px: number | null, grow?: boolean) => void

export const WidgetFitContext = createContext<ReportFitHeight | null>(null)
