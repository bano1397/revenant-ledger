import { useState } from "react";
import { Button, FOCUS_RING } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { useLanguage } from "../../state/LanguageProvider";
import { getVoiceAccepted, setVoiceAccepted } from "../../state/storage";
import { useReducedMotion } from "../../state/useReducedMotion";
import { useSpeechInput } from "../../state/useSpeechInput";
import { VoiceNotice } from "./VoiceNotice";

export interface VoiceInputOptions {
  /** Puts the transcript into the text field; never sends it (Requirement 14.8). */
  onTranscript: (text: string) => void;
}

/**
 * Microphone button, listening state and failure message (Requirements 14.3
 * to 14.8, 14.22, 6.6, 6.7). Nothing is rendered when the browser has no
 * Speech_Input; the text field then works alone.
 */
export function useVoiceInput({ onTranscript }: VoiceInputOptions) {
  const { lang, t } = useLanguage();
  const reduced = useReducedMotion();
  const input = useSpeechInput(lang, onTranscript);
  const [noticeOpen, setNoticeOpen] = useState(false);

  const pressMic = () => {
    if (input.listening) {
      input.stop();
      return;
    }
    if (!getVoiceAccepted()) {
      setNoticeOpen(true);
      return;
    }
    input.start();
  };
  const accept = () => {
    setVoiceAccepted();
    setNoticeOpen(false);
    input.start();
  };
  const decline = () => setNoticeOpen(false);

  if (!input.supported) return { button: null, status: null };

  const button = (
    <span className="relative inline-flex shrink-0">
      {input.listening && (
        <span
          aria-hidden="true"
          data-testid="listening-ring"
          data-animated={reduced ? "false" : "true"}
          className={`pointer-events-none absolute -inset-1 rounded-2xl border-2 border-lantern-300 ${reduced ? "" : "animate-ping"}`}
        />
      )}
      <Button
        icon={input.listening ? "stop" : "mic"}
        label={t(input.listening ? "ask.voice.stop" : "ask.voice.start")}
        iconOnly
        aria-pressed={input.listening}
        onClick={pressMic}
        className="min-h-12"
      />
    </span>
  );

  const status = (
    <>
      <div role="status" aria-live="polite" className="empty:hidden">
        {input.listening && (
          <p className="flex items-center gap-2 text-base font-semibold text-lantern-300">
            <Icon name="mic" />
            <span>{t("ask.voice.listening")}</span>
          </p>
        )}
      </div>
      {input.errorKey !== null && !input.listening && (
        <p role="alert" data-voice-error={input.error ?? ""} className="flex items-start gap-2 text-base text-blood-300">
          <Icon name="alert" />
          <span>{t(input.errorKey)}</span>
        </p>
      )}
      <button
        type="button"
        onClick={() => setNoticeOpen(true)}
        className={`inline-flex min-h-12 items-center gap-2 self-start text-base text-lantern-300 underline underline-offset-4 ${FOCUS_RING}`}
      >
        <Icon name="lock" />
        <span>{t("ask.voice.privacyLink")}</span>
      </button>
      {noticeOpen && <VoiceNotice onAccept={accept} onDecline={decline} />}
    </>
  );

  return { button, status };
}
