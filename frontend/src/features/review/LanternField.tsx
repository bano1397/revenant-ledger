import type { ReactNode } from "react";
import { Icon } from "../../components/Icon";
import type { MessageKey } from "../../i18n";
import type { LanternState } from "../../lib/lantern";
import { useLanguage } from "../../state/LanguageProvider";
import { useReducedMotion } from "../../state/useReducedMotion";

/** Pulse of the Lantern_Glow; only the halo (box-shadow) animates, never the text. */
export const GLOW_ANIMATION_CLASS = "animate-gk-glow";
/** Static amber outline and halo: the glow under Reduced_Motion (Requirement 11.12). */
const GLOW_STATIC = "shadow-[0_0_0_2px_#f5b941,0_0_14px_4px_rgba(245,185,65,0.45)]";
/** Steady amber outline for `medium`, visibly weaker than the glow and never animated (Requirement 11.3). */
const CHECK_OUTLINE = "shadow-[0_0_0_2px_#e09a1f]";

const MARKER_TEXT: Record<"low" | "medium", MessageKey> = {
  low: "field.checkThis",
  medium: "field.pleaseCheck",
};

/**
 * Splits a Rupee_Display text into digit groups so each group carries the
 * glow (Requirement 11.5). The text is unchanged: same characters, same order.
 */
export function GlowAmount({ text }: { text: string }) {
  const parts = text.split(/([0-9\u06F0-\u06F9][0-9\u06F0-\u06F9,.\u066B\u066C]*)/u);
  return (
    <span className="tabular-nums" style={{ unicodeBidi: "isolate" }} data-glow-amount="true">
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <span key={i} data-digit-group="true" className="rounded-sm px-0.5 shadow-[0_0_0_1px_#f5b941]">
            {part}
          </span>
        ) : (
          part
        ),
      )}
    </span>
  );
}

export interface LanternFieldProps {
  /** From `lanternState(field, acknowledged)`. */
  state: LanternState;
  /** The field's display; shown as is, at full opacity, never blurred or recoloured. */
  children: ReactNode;
}

/**
 * Lantern_Glow around one field (Requirement 11): `glow` (low or unclear)
 * pulses with a lantern icon and text, `check` (medium) is a steady outline
 * with icon and text, `none` renders the value alone. The marker text is
 * shown next to the value so the glow adds information and hides none. An
 * unclear field's value already reads "unclear" with the lantern icon, so no
 * second marker is added for it.
 */
export function LanternField({ state, children }: LanternFieldProps) {
  const { t } = useLanguage();
  const reducedMotion = useReducedMotion();
  if (state.level === "none") return <>{children}</>;
  const glow = state.level === "glow";
  const ring = glow ? `${GLOW_STATIC} ${reducedMotion ? "" : GLOW_ANIMATION_CLASS}` : CHECK_OUTLINE;
  const marker = state.reason === "low" || state.reason === "medium" ? MARKER_TEXT[state.reason] : undefined;
  return (
    <span
      data-lantern={state.level}
      data-lantern-reason={state.reason ?? undefined}
      className="inline-flex flex-wrap items-center gap-2"
    >
      <span className={`inline-flex items-center rounded-lg px-2 py-1 ${ring}`.trim()} data-lantern-ring="true">
        {children}
      </span>
      {marker !== undefined && (
        <span
          data-lantern-marker={state.reason}
          className={`inline-flex items-center gap-1 text-sm font-semibold ${glow ? "text-lantern-300" : "text-lantern-200"}`}
        >
          <Icon name={glow ? "lantern" : "warning"} size={18} />
          <span>{t(marker)}</span>
        </span>
      )}
    </span>
  );
}
