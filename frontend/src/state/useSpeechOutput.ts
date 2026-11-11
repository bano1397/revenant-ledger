import { useCallback, useEffect, useRef, useState } from "react";
import type { MessageKey } from "../i18n";
import type { Language } from "../i18n/language";

/**
 * Voice language per interface Language (Requirement 6.3): Urdu voice for
 * `ur`; Roman Urdu is Latin script, so `roman` and `en` use the English voice.
 */
export function voiceLangPrefix(lang: Language): "ur" | "en" {
  return lang === "ur" ? "ur" : "en";
}

/** The first voice whose `lang` starts with the prefix for `lang`; never a voice of another language. */
export function voiceFor(lang: Language, voices: readonly SpeechSynthesisVoice[]): SpeechSynthesisVoice | undefined {
  const prefix = voiceLangPrefix(lang);
  return voices.find((v) => {
    const code = v.lang.toLowerCase().replace("_", "-");
    return code === prefix || code.startsWith(`${prefix}-`);
  });
}

export const SPEECH_UNAVAILABLE_KEY = "speech.unavailable" satisfies MessageKey;

export interface SpeechOutput {
  /** False when the browser has no `speechSynthesis`; then no "read aloud" button is rendered (Requirement 6.7). */
  supported: boolean;
  /** Id of the item being spoken, or null. */
  speakingId: string | null;
  /** Id of the item that could not be read aloud, or null. */
  unavailableId: string | null;
  /** Message key to show next to `unavailableId` (Requirement 6.10). */
  unavailableKey: MessageKey;
  /** Pressing the same item stops it; pressing another stops the current one and starts the new one (Requirement 6.9). */
  toggle: (id: string, text: string, lang: Language) => void;
  stop: () => void;
}

function synth(): SpeechSynthesis | null {
  if (typeof window === "undefined") return null;
  return "speechSynthesis" in window && window.speechSynthesis ? window.speechSynthesis : null;
}

/** Reads text aloud on the device only (Requirement 6.8). */
export function useSpeechOutput(): SpeechOutput {
  const engine = synth();
  const supported = engine !== null && typeof window.SpeechSynthesisUtterance === "function";
  const [speakingId, setSpeakingId] = useState<string | null>(null);
  const [unavailableId, setUnavailableId] = useState<string | null>(null);
  const currentRef = useRef<SpeechSynthesisUtterance | null>(null);
  const speakingIdRef = useRef<string | null>(null);

  const stop = useCallback(() => {
    currentRef.current = null;
    speakingIdRef.current = null;
    synth()?.cancel();
    setSpeakingId(null);
  }, []);

  const toggle = useCallback(
    (id: string, text: string, lang: Language) => {
      const s = synth();
      if (!s) return;
      const wasSame = currentRef.current !== null && speakingIdRef.current === id;
      currentRef.current = null;
      s.cancel();
      setSpeakingId(null);
      speakingIdRef.current = null;
      if (wasSame) return;

      const voice = voiceFor(lang, s.getVoices());
      if (!voice) {
        setUnavailableId(id);
        return;
      }
      setUnavailableId((prev) => (prev === id ? null : prev));
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.voice = voice;
      utterance.lang = voice.lang;
      utterance.onend = () => {
        if (currentRef.current !== utterance) return;
        currentRef.current = null;
        speakingIdRef.current = null;
        setSpeakingId(null);
      };
      utterance.onerror = (event) => {
        if (currentRef.current !== utterance) return;
        currentRef.current = null;
        speakingIdRef.current = null;
        setSpeakingId(null);
        if (event.error !== "interrupted" && event.error !== "canceled") setUnavailableId(id);
      };
      currentRef.current = utterance;
      speakingIdRef.current = id;
      setSpeakingId(id);
      s.speak(utterance);
    },
    [],
  );

  useEffect(
    () => () => {
      if (currentRef.current) synth()?.cancel();
      currentRef.current = null;
    },
    [],
  );

  return { supported, speakingId, unavailableId, unavailableKey: SPEECH_UNAVAILABLE_KEY, toggle, stop };
}
