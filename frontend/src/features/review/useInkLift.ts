import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type RefObject } from "react";
import { flushSync } from "react-dom";
import type { PageRow } from "../../api/schemas";
import { inkRowsFromPageRows, planInkLift, type InkEntry, type InkPlan } from "../../lib/inkPlan";
import type { TextDirection } from "../../i18n";
import { cardDomId } from "./PageCard";

/** Viewport box of one band and the move that lands it on its Page_Card. */
export interface InkMeasure {
  left: number;
  top: number;
  width: number;
  height: number;
  dx: number;
  dy: number;
  s: number;
}

interface InkRun {
  id: number;
  plan: InkPlan;
  /** Filled by the single measurement pass right after the run starts. */
  measures: ReadonlyMap<string, InkMeasure> | null;
}

/** Card props while the lift plays; the card stays a real, focusable element. */
export interface InkCardProps {
  className?: string;
  style?: CSSProperties;
}

export interface InkLiftController {
  playing: boolean;
  /** Number of times the lift has started (for the "plays once" check). */
  plays: number;
  entries: readonly InkEntry[];
  measures: ReadonlyMap<string, InkMeasure> | null;
  /** Element that holds the photo bands (`[data-ink-band]`). */
  layerRef: RefObject<HTMLDivElement | null>;
  play: () => void;
  cancel: () => void;
  cardProps: (rowId: string) => InkCardProps;
}

/** Extra time after the plan before the end timer fires. */
const END_SLACK_MS = 50;
const CANCEL_EVENTS = ["pointerdown", "keydown", "touchstart"] as const;
const MIN_SCALE = 0.2;
const MAX_SCALE = 3;

const clamp = (v: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, v));

/**
 * Translate and scale that move a band onto its card, with the origin at the
 * band's top-left corner. The band lands on the card's inline-start edge, so
 * in RTL it meets the card's right edge.
 */
export function inkMove(band: DOMRect, card: DOMRect, dir: TextDirection): Pick<InkMeasure, "dx" | "dy" | "s"> {
  const s = band.width > 0 && card.width > 0 ? clamp(card.width / band.width, MIN_SCALE, MAX_SCALE) : 1;
  const dx = dir === "rtl" ? card.right - band.left - band.width * s : card.left - band.left;
  return { dx, dy: card.top - band.top, s };
}

function measureAll(layer: HTMLElement | null, entries: readonly InkEntry[], dir: TextDirection): Map<string, InkMeasure> {
  const out = new Map<string, InkMeasure>();
  if (layer === null) return out;
  const bands = new Map<string, HTMLElement>();
  for (const el of layer.querySelectorAll<HTMLElement>("[data-ink-band]")) bands.set(el.dataset.inkBand ?? "", el);
  for (const entry of entries) {
    if (!entry.liftable) continue;
    const band = bands.get(entry.rowId);
    const card = document.getElementById(cardDomId(entry.rowId));
    if (band === undefined || card === null) continue;
    const b = band.getBoundingClientRect();
    const c = card.getBoundingClientRect();
    out.set(entry.rowId, { left: b.left, top: b.top, width: b.width, height: b.height, ...inkMove(b, c, dir) });
  }
  return out;
}

/**
 * Ink_Lift_Animation controller (Requirement 9). It reads rows and never
 * writes them (9.12). While playing, any pointer, touch or key input cancels
 * the lift in the same frame and still reaches its target (9.11).
 */
export function useInkLift(rows: readonly PageRow[], reducedMotion: boolean, dir: TextDirection): InkLiftController {
  const [run, setRun] = useState<InkRun | null>(null);
  const [plays, setPlays] = useState(0);
  const layerRef = useRef<HTMLDivElement | null>(null);
  const rowsRef = useRef(rows);
  rowsRef.current = rows;

  const play = useCallback(() => {
    if (reducedMotion) return;
    const plan = planInkLift(inkRowsFromPageRows(rowsRef.current), false);
    if (plan.entries.length === 0) return;
    setRun((prev) => ({ id: (prev?.id ?? 0) + 1, plan, measures: null }));
    setPlays((n) => n + 1);
  }, [reducedMotion]);

  const cancel = useCallback(() => setRun(null), []);

  // One measurement pass before the first paint of the run.
  const runId = run?.id;
  const needsMeasure = run !== null && run.measures === null;
  useLayoutEffect(() => {
    if (!needsMeasure) return;
    setRun((r) => (r === null || r.id !== runId ? r : { ...r, measures: measureAll(layerRef.current, r.plan.entries, dir) }));
  }, [needsMeasure, runId, dir]);

  // Cancel listeners and the end timer, only while playing.
  const totalMs = run?.plan.totalMs;
  useEffect(() => {
    if (totalMs === undefined) return;
    const stop = () => flushSync(() => setRun(null));
    const opts: AddEventListenerOptions = { capture: true, passive: true };
    for (const type of CANCEL_EVENTS) document.addEventListener(type, stop, opts);
    const timer = window.setTimeout(() => setRun(null), totalMs + END_SLACK_MS);
    return () => {
      for (const type of CANCEL_EVENTS) document.removeEventListener(type, stop, opts);
      window.clearTimeout(timer);
    };
  }, [runId, totalMs]);

  // Reduced_Motion turned on mid-play: show everything at rest.
  useEffect(() => {
    if (reducedMotion) setRun(null);
  }, [reducedMotion]);

  const byRow = useMemo(() => new Map((run?.plan.entries ?? []).map((e) => [e.rowId, e])), [run]);

  const cardProps = useCallback(
    (rowId: string): InkCardProps => {
      const entry = byRow.get(rowId);
      if (entry === undefined) return {};
      return {
        className: "gk-card-in",
        style: { animationDelay: `${entry.cardFadeStartMs}ms`, animationDuration: `${entry.cardFadeMs}ms` },
      };
    },
    [byRow],
  );

  return {
    playing: run !== null,
    plays,
    entries: run?.plan.entries ?? [],
    measures: run?.measures ?? null,
    layerRef,
    play,
    cancel,
    cardProps,
  };
}
