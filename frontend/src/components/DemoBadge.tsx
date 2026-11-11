import { useNavigate } from "react-router-dom";
import type { MessageKey } from "../i18n";
import { ROUTE_PATTERNS } from "../routes";
import { useDemo, type DemoSource } from "../state/DemoProvider";
import { useLanguage } from "../state/LanguageProvider";
import { Button } from "./Button";
import { Icon } from "./Icon";

/** Provenance wording: a `sample_data` fixture never claims a live read (Requirement 20.15). */
export function sourceKey(source: DemoSource): MessageKey {
  return source === "live_gemini" ? "demo.source.live" : "demo.source.sample";
}

export function noteKey(source: DemoSource): MessageKey {
  return source === "live_gemini" ? "demo.note.live" : "demo.note.sample";
}

/**
 * Demo_Badge (Requirement 20.7): icon and text in the active Language, with
 * the fixture's provenance, and no close control.
 */
export function DemoBadge() {
  const { t } = useLanguage();
  const { on, source } = useDemo();
  if (!on || source === null) return null;
  return (
    <p
      data-testid="demo-badge"
      className="flex min-h-12 items-center gap-2 rounded-xl border-2 border-lantern-400 bg-ink-900 px-3 text-base text-paper-50"
    >
      <Icon name="ghost" size={20} className="text-lantern-300" />
      <span className="font-bold">{t("demo.badge")}</span>
      <span className="text-paper-100">· {t(sourceKey(source))}</span>
    </p>
  );
}

/**
 * "Exit demo" (Requirements 20.12, 20.13), or the demo-build text that
 * replaces it (Requirement 20.14).
 */
export function DemoExitControl() {
  const { t } = useLanguage();
  const { on, build, exit } = useDemo();
  const navigate = useNavigate();
  if (!on) return null;
  if (build) {
    return (
      <p data-testid="demo-build-note" className="flex min-h-12 items-center gap-2 text-base text-paper-100">
        <Icon name="info" size={20} />
        <span>{t("demo.buildNote")}</span>
      </p>
    );
  }
  return (
    <Button
      icon="reject"
      label={t("demo.exit")}
      data-action="exit-demo"
      onClick={() => {
        exit();
        navigate(ROUTE_PATTERNS.capture);
      }}
    />
  );
}

/** The "recorded sample" line on Review, Customers, Reminders and Ask (Requirement 20.8). */
export function DemoSampleNote() {
  const { t } = useLanguage();
  const { on, source } = useDemo();
  if (!on || source === null) return null;
  return (
    <p data-demo-note={source} className="flex items-start gap-2 rounded-xl bg-night-800 p-3 text-base text-paper-100">
      <Icon name="info" size={20} className="mt-0.5 text-lantern-300" />
      <span>{t(noteKey(source))}</span>
    </p>
  );
}
