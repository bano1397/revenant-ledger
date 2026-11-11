import { useState, type ReactNode } from "react";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { useLanguage } from "../../state/LanguageProvider";

/** Zoom levels of the page photo: 100 % to 400 % in steps of 100 % (Requirement 10.3). */
export const ZOOM_MIN = 100;
export const ZOOM_MAX = 400;
export const ZOOM_STEP = 100;

export interface PhotoZoomProps {
  src: string;
  alt: string;
  /**
   * Layer drawn over the photo inside its `position: relative` box, which has
   * the photo's size at every zoom level. Task 8.5 puts the InkLayer here and
   * positions bands with percentage boxes.
   */
  overlay?: ReactNode;
}

/**
 * The page photo in a scroll container. Zoom widens the photo box, so the
 * shopkeeper can scroll across the enlarged handwriting.
 */
export function PhotoZoom({ src, alt, overlay }: PhotoZoomProps) {
  const { t, formatNumber } = useLanguage();
  const [zoom, setZoom] = useState(ZOOM_MIN);
  const [failed, setFailed] = useState(false);
  const step = (delta: number) => setZoom((z) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, z + delta)));
  return (
    <figure className="flex flex-col gap-3">
      <div className="max-h-[70vh] overflow-auto rounded-xl border-2 border-night-600 bg-night-900">
        <div className="relative" style={{ width: `${zoom}%` }} data-zoom={zoom}>
          {failed ? (
            <p className="flex min-h-24 items-center gap-2 p-4 text-paper-100" data-photo="unavailable">
              <Icon name="info" size={24} />
              <span>{t("review.photoUnavailable")}</span>
            </p>
          ) : (
            <img src={src} alt={alt} className="block h-auto w-full" onError={() => setFailed(true)} />
          )}
          {overlay}
        </div>
      </div>
      <div role="group" aria-label={t("review.zoomLabel")} className="flex flex-wrap items-center gap-3">
        <Button
          icon="zoomOut"
          label={t("review.zoomOut")}
          disabled={zoom <= ZOOM_MIN}
          onClick={() => step(-ZOOM_STEP)}
        />
        <output aria-live="polite" className="min-w-24 text-center tabular-nums" data-zoom-value={zoom}>
          {t("review.zoomValue", { percent: formatNumber(zoom) })}
        </output>
        <Button
          icon="zoomIn"
          label={t("review.zoomIn")}
          disabled={zoom >= ZOOM_MAX}
          onClick={() => step(ZOOM_STEP)}
        />
      </div>
    </figure>
  );
}
