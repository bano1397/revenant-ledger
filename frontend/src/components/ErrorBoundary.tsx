import { Component, type ReactNode } from "react";
import { dirOf, docLangOf, LANGUAGES, translate } from "../i18n";
import { BUTTON_BASE, FOCUS_RING } from "./Button";
import { Icon } from "./Icon";

interface State {
  failed: boolean;
}

/**
 * Last-resort panel for a render error. It reads no context (the failing
 * provider may be the cause), shows the text in all three Languages, and logs
 * nothing: no componentDidCatch and no console call (Requirement 16.7).
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  override state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return <CrashPanel />;
  }
}

export function CrashPanel() {
  return (
    <main role="alert" className="mx-auto flex max-w-xl flex-col gap-6 p-6 text-paper-50">
      <h1 className="flex items-center gap-2 text-2xl font-bold">
        <Icon name="ghost" className="gk-decor text-lantern-300" />
        {translate("en", "app.name")}
      </h1>
      {LANGUAGES.map((lang) => (
        <section key={lang} lang={docLangOf(lang)} dir={dirOf(lang)} className="flex flex-col gap-2 text-start">
          <h2 className="text-xl font-semibold">{translate(lang, "shell.crash.title")}</h2>
          <p>{translate(lang, "shell.crash.body")}</p>
        </section>
      ))}
      <button
        type="button"
        onClick={() => window.location.reload()}
        className={`${BUTTON_BASE} ${FOCUS_RING} flex-wrap bg-lantern-400 py-2 text-ink-900 hover:bg-lantern-300`}
      >
        <Icon name="refresh" />
        {LANGUAGES.map((lang) => (
          <span key={lang} lang={docLangOf(lang)} dir={dirOf(lang)}>
            {translate(lang, "shell.crash.reload")}
          </span>
        ))}
      </button>
    </main>
  );
}
