import type { CSSProperties, RefObject } from "react";
import { createPortal } from "react-dom";
import type { BBox } from "../../api/schemas";
import type { TextDirection } from "../../i18n";
import type { InkEntry } from "../../lib/inkPlan";
import type { InkMeasure } from "./useInkLift";

export interface InkLayerProps {
  /** The page photo URL; the ink is a clone of its real pixels. */
  src: string;
  entries: readonly InkEntry[];
  bboxes: ReadonlyMap<string, BBox>;
  measures: ReadonlyMap<string, InkMeasure> | null;
  layerRef: RefObject<HTMLDivElement | null>;
  dir: TextDirection;
}

const pct = (v: number): string => `${v * 100}%`;

/** Band box on the photo, with a logical inline start (the photo itself never mirrors). */
export function bandStyle(b: BBox, dir: TextDirection): CSSProperties {
  return {
    insetInlineStart: pct(dir === "rtl" ? 1 - b.x_max : b.x_min),
    top: pct(b.y_min),
    width: pct(b.x_max - b.x_min),
    height: pct(b.y_max - b.y_min),
  };
}

/** Background size and position that show exactly the bbox region of the photo. */
export function cloneBackground(src: string, b: BBox): CSSProperties {
  const w = b.x_max - b.x_min;
  const h = b.y_max - b.y_min;
  const pos = (start: number, size: number): string => (size < 1 ? pct(start / (1 - size)) : "0%");
  return {
    backgroundImage: `url(${JSON.stringify(src)})`,
    backgroundRepeat: "no-repeat",
    backgroundSize: `${100 / w}% ${100 / h}%`,
    backgroundPosition: `${pos(b.x_min, w)} ${pos(b.y_min, h)}`,
  };
}

/**
 * Ink_Lift decoration (Requirements 9.4, 9.5, 9.7, 5.15). A lantern band marks
 * each liftable line on the photo; a clone of that band's handwriting starts
 * over it and moves into the card with `transform` and `opacity` only. The
 * clones live in a fixed layer on `document.body` so the photo's scroll box
 * does not clip them. Nothing here takes pointer input or is announced.
 */
export function InkLayer({ src, entries, bboxes, measures, layerRef, dir }: InkLayerProps) {
  const liftable = entries.filter((e) => e.liftable && bboxes.has(e.rowId));
  return (
    <div ref={layerRef} aria-hidden="true" className="gk-decor absolute inset-0" data-ink-layer="true">
      {liftable.map((e) => (
        <div
          key={e.rowId}
          data-ink-band={e.rowId}
          className="absolute rounded-md bg-lantern-300/15 ring-2 ring-lantern-400/70"
          style={bandStyle(bboxes.get(e.rowId) as BBox, dir)}
        />
      ))}
      {measures !== null &&
        createPortal(
          <div aria-hidden="true" className="gk-decor fixed inset-0 z-40 overflow-hidden" data-ink-clones="true">
            {liftable.map((e) => {
              const m = measures.get(e.rowId);
              if (m === undefined) return null;
              const style = {
                // Viewport pixels from getBoundingClientRect are physical, so the clone uses them as is.
                left: m.left,
                top: m.top,
                width: m.width,
                height: m.height,
                "--dx": `${m.dx}px`,
                "--dy": `${m.dy}px`,
                "--s": String(m.s),
                animationDelay: `${e.startMs}ms`,
                animationDuration: `${e.liftMs}ms`,
                ...cloneBackground(src, bboxes.get(e.rowId) as BBox),
              } as CSSProperties;
              return <div key={e.rowId} data-ink-clone={e.rowId} className="gk-ink-lift absolute" style={style} />;
            })}
          </div>,
          document.body,
        )}
    </div>
  );
}
