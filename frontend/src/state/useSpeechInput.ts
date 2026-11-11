import { useCallback, useEffect, useRef, useState } from "react";
import type { MessageKey } from "../i18n";
import type { Language } from "../i18n/language";

/** Listening stops with `no_speech` if nothing is heard in this time (Requirement 14.22). */
export const NO_SPEECH_TIMEOUT_MS = 10_000;

export type SpeechInputError = "denied" | "no_speech" | "network" | "failed";

/** Minimal shape of the Web Speech API recognizer used here. */
export interface Recognizer {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  onspeechstart: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
export type RecognizerCtor = new () => Recognizer;

/** `SpeechRecognition` or `webkitSpeechRecognition`, or undefined when absent (Requirement 6.7). */
export function recognizerCtor(): RecognizerCtor | undefined {
  if (typeof window === "undefined") return undefined;
  const w = window as unknown as { SpeechRecognition?: RecognizerCtor; webkitSpeechRecognition?: RecognizerCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

/**
 * Recognition language per interface Language: Roman Urdu is spoken Urdu,
 * so `ur` and `roman` listen in `ur-PK`; `en` listens in `en-US`.
 */
export function recognitionLang(lang: Language): "ur-PK" | "en-US" {
  return lang === "en" ? "en-US" : "ur-PK";
}

/** Maps a `SpeechRecognitionErrorEvent.error` to a cause; `null` for our own abort. */
export function mapRecognitionError(code: string): SpeechInputError | null {
  switch (code) {
    case "not-allowed":
    case "service-not-allowed":
      return "denied";
    case "no-speech":
      return "no_speech";
    case "network":
      return "network";
    case "aborted":
      return null;
    default:
      return "failed";
  }
}

const ERROR_KEYS = {
  denied: "speech.inputDenied",
  no_speech: "speech.inputNoSpeech",
  network: "speech.inputNetwork",
  failed: "speech.inputFailed",
} as const satisfies Record<SpeechInputError, MessageKey>;

export function speechInputErrorKey(error: SpeechInputError): MessageKey {
  return ERROR_KEYS[error];
}

export interface SpeechInput {
  supported: boolean;
  listening: boolean;
  error: SpeechInputError | null;
  /** Message key naming the cause of `error`, or null. */
  errorKey: MessageKey | null;
  start: () => void;
  stop: () => void;
}

/**
 * Speech_Input. The transcript is only handed to `onTranscript` (which puts it
 * in the text field); this hook never sends anything (Requirement 14.7).
 */
export function useSpeechInput(lang: Language, onTranscript: (text: string) => void): SpeechInput {
  const Ctor = recognizerCtor();
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<SpeechInputError | null>(null);
  const recRef = useRef<Recognizer | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onTranscriptRef = useRef(onTranscript);
  onTranscriptRef.current = onTranscript;

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) clearTimeout(timerRef.current);
    timerRef.current = null;
  }, []);

  const end = useCallback(
    (cause: SpeechInputError | null) => {
      clearTimer();
      const rec = recRef.current;
      recRef.current = null;
      if (rec) {
        rec.onresult = rec.onerror = rec.onend = rec.onspeechstart = null;
        rec.abort();
      }
      setListening(false);
      if (cause) setError(cause);
    },
    [clearTimer],
  );

  const start = useCallback(() => {
    const C = recognizerCtor();
    if (!C) return;
    end(null);
    setError(null);
    const rec = new C();
    rec.lang = recognitionLang(lang);
    rec.continuous = false;
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onspeechstart = clearTimer;
    rec.onresult = (event) => {
      if (recRef.current !== rec) return;
      const text = event.results[0]?.[0]?.transcript ?? "";
      clearTimer();
      if (text.trim() !== "") onTranscriptRef.current(text);
    };
    rec.onerror = (event) => {
      if (recRef.current !== rec) return;
      const cause = mapRecognitionError(event.error);
      if (cause) end(cause);
    };
    rec.onend = () => {
      if (recRef.current !== rec) return;
      clearTimer();
      recRef.current = null;
      setListening(false);
    };
    recRef.current = rec;
    try {
      rec.start();
    } catch {
      end("failed");
      return;
    }
    setListening(true);
    timerRef.current = setTimeout(() => end("no_speech"), NO_SPEECH_TIMEOUT_MS);
  }, [lang, end, clearTimer]);

  const stop = useCallback(() => end(null), [end]);

  useEffect(() => () => end(null), [end]);

  return {
    supported: Ctor !== undefined,
    listening,
    error,
    errorKey: error ? speechInputErrorKey(error) : null,
    start,
    stop,
  };
}
