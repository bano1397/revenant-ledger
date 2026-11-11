import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { translate } from "../../src/i18n";
import { useAckStore } from "../../src/state/useAckStore";
import { useObjectUrl } from "../../src/state/useObjectUrl";
import { useReducedMotion } from "../../src/state/useReducedMotion";
import { LOADING_DELAY_MS, useRequest } from "../../src/state/useRequest";
import {
  NO_SPEECH_TIMEOUT_MS,
  mapRecognitionError,
  recognitionLang,
  useSpeechInput,
  type Recognizer,
} from "../../src/state/useSpeechInput";
import { useSpeechOutput, voiceFor } from "../../src/state/useSpeechOutput";

type W = Record<string, unknown>;
const win = window as unknown as W;

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("useRequest", () => {
  beforeEach(() => vi.useFakeTimers());

  it("shows loading only after 400 ms and removes it on success", async () => {
    const d = deferred<number>();
    const { result } = renderHook(() => useRequest(() => d.promise, []));
    expect(result.current.status).toBe("loading");
    act(() => vi.advanceTimersByTime(LOADING_DELAY_MS - 1));
    expect(result.current.showLoading).toBe(false);
    act(() => vi.advanceTimersByTime(1));
    expect(result.current.showLoading).toBe(true);
    await act(async () => d.resolve(7));
    expect(result.current).toMatchObject({ status: "success", data: 7, showLoading: false });
  });

  it("never shows loading for a request faster than 400 ms", async () => {
    const { result } = renderHook(() => useRequest(async () => 1, []));
    await act(async () => {});
    act(() => vi.advanceTimersByTime(1000));
    expect(result.current).toMatchObject({ status: "success", showLoading: false });
  });

  it("reports an error and retry re-sends the same request", async () => {
    let calls = 0;
    const fn = vi.fn(async () => {
      calls += 1;
      if (calls === 1) throw new Error("boom");
      return "ok";
    });
    const { result } = renderHook(() => useRequest(fn, []));
    await act(async () => {});
    expect(result.current.status).toBe("error");
    expect((result.current.error as Error).message).toBe("boom");
    await act(async () => result.current.retry());
    expect(fn).toHaveBeenCalledTimes(2);
    expect(result.current).toMatchObject({ status: "success", data: "ok", error: undefined });
  });

  it("aborts the request on unmount and ignores its result", async () => {
    let signal: AbortSignal | undefined;
    const d = deferred<number>();
    const { result, unmount } = renderHook(() =>
      useRequest((s) => {
        signal = s;
        return d.promise;
      }, []),
    );
    const before = result.current;
    unmount();
    expect(signal?.aborted).toBe(true);
    await act(async () => d.resolve(1));
    expect(before.status).toBe("loading");
  });

  it("does not run until `run` when immediate is false", async () => {
    const fn = vi.fn(async () => 1);
    const { result } = renderHook(() => useRequest(fn, [], { immediate: false }));
    expect(result.current.status).toBe("idle");
    expect(fn).not.toHaveBeenCalled();
    await act(async () => result.current.run());
    expect(result.current.status).toBe("success");
  });
});

describe("useObjectUrl", () => {
  const original = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
  afterEach(() => {
    Object.assign(URL, { createObjectURL: original.create, revokeObjectURL: original.revoke });
  });

  it("creates one URL and revokes it on unmount", () => {
    const create = vi.fn(() => "blob:one");
    const revoke = vi.fn();
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke });
    const blob = new Blob(["x"], { type: "image/png" });
    const { result, unmount } = renderHook(() => useObjectUrl(blob));
    expect(result.current).toBe("blob:one");
    expect(create).toHaveBeenCalledTimes(1);
    expect(revoke).not.toHaveBeenCalled();
    unmount();
    expect(revoke).toHaveBeenCalledWith("blob:one");
  });

  it("revokes the old URL when the blob changes and returns nothing without a blob", () => {
    let n = 0;
    const revoke = vi.fn();
    Object.assign(URL, { createObjectURL: vi.fn(() => `blob:${++n}`), revokeObjectURL: revoke });
    const { result, rerender } = renderHook(({ b }: { b: Blob | null }) => useObjectUrl(b), {
      initialProps: { b: new Blob(["a"]) as Blob | null },
    });
    rerender({ b: new Blob(["b"]) });
    expect(revoke).toHaveBeenCalledWith("blob:1");
    expect(result.current).toBe("blob:2");
    rerender({ b: null });
    expect(revoke).toHaveBeenCalledWith("blob:2");
    expect(result.current).toBeUndefined();
  });
});

describe("useReducedMotion", () => {
  it("follows matchMedia and its change events", () => {
    const listeners = new Set<() => void>();
    const mql = {
      matches: false,
      addEventListener: (_: string, l: () => void) => listeners.add(l),
      removeEventListener: (_: string, l: () => void) => listeners.delete(l),
    };
    const matchMedia = vi.fn(() => mql);
    win.matchMedia = matchMedia;
    const { result, unmount } = renderHook(() => useReducedMotion());
    expect(matchMedia).toHaveBeenCalledWith("(prefers-reduced-motion: reduce)");
    expect(result.current).toBe(false);
    act(() => {
      mql.matches = true;
      listeners.forEach((l) => l());
    });
    expect(result.current).toBe(true);
    unmount();
    expect(listeners.size).toBe(0);
    delete win.matchMedia;
  });

  it("is false when matchMedia is missing", () => {
    delete win.matchMedia;
    const { result } = renderHook(() => useReducedMotion());
    expect(result.current).toBe(false);
  });
});

describe("useAckStore", () => {
  it("keeps acknowledgements in memory per row and field, and a new mount starts empty", () => {
    const { result, unmount } = renderHook(() => useAckStore());
    act(() => result.current.acknowledge("r1", "amount_paisa"));
    act(() => result.current.acknowledge("r1", "amount_paisa"));
    act(() => result.current.acknowledge("r2", "date"));
    expect(result.current.isAcknowledged("r1", "amount_paisa")).toBe(true);
    expect(result.current.isAcknowledged("r1", "date")).toBe(false);
    expect(result.current.size).toBe(2);
    act(() => result.current.clearRow("r1"));
    expect(result.current.isAcknowledged("r1", "amount_paisa")).toBe(false);
    expect(result.current.isAcknowledged("r2", "date")).toBe(true);
    expect(localStorage.length).toBe(0);
    unmount();
    const fresh = renderHook(() => useAckStore());
    expect(fresh.result.current.size).toBe(0);
  });
});

class FakeUtterance {
  text: string;
  voice: SpeechSynthesisVoice | null = null;
  lang = "";
  onend: (() => void) | null = null;
  onerror: ((e: { error: string }) => void) | null = null;
  constructor(text: string) {
    this.text = text;
  }
}

function voice(lang: string): SpeechSynthesisVoice {
  return { lang, name: lang, default: false, localService: true, voiceURI: lang } as SpeechSynthesisVoice;
}

function installSynth(voices: SpeechSynthesisVoice[]) {
  const spoken: FakeUtterance[] = [];
  const synth = {
    getVoices: vi.fn(() => voices),
    speak: vi.fn((u: FakeUtterance) => spoken.push(u)),
    cancel: vi.fn(),
  };
  win.speechSynthesis = synth;
  win.SpeechSynthesisUtterance = FakeUtterance;
  return { synth, spoken };
}

describe("useSpeechOutput", () => {
  afterEach(() => {
    delete win.speechSynthesis;
    delete win.SpeechSynthesisUtterance;
  });

  it("picks the Urdu voice for ur and the English voice for roman and en", () => {
    const voices = [voice("en-US"), voice("ur-PK")];
    expect(voiceFor("ur", voices)?.lang).toBe("ur-PK");
    expect(voiceFor("roman", voices)?.lang).toBe("en-US");
    expect(voiceFor("en", voices)?.lang).toBe("en-US");
    expect(voiceFor("ur", [voice("en-GB"), voice("hi-IN")])).toBeUndefined();
  });

  it("is unsupported without speechSynthesis", () => {
    const { result } = renderHook(() => useSpeechOutput());
    expect(result.current.supported).toBe(false);
  });

  it("speaks with the matching voice; the same button stops it, another switches", () => {
    const { synth, spoken } = installSynth([voice("en-US"), voice("ur-PK")]);
    const { result } = renderHook(() => useSpeechOutput());
    expect(result.current.supported).toBe(true);
    act(() => result.current.toggle("a", "Ali 500", "ur"));
    expect(spoken[0]?.voice?.lang).toBe("ur-PK");
    expect(spoken[0]?.lang).toBe("ur-PK");
    expect(result.current.speakingId).toBe("a");

    act(() => result.current.toggle("a", "Ali 500", "ur"));
    expect(synth.cancel).toHaveBeenCalledTimes(2);
    expect(spoken).toHaveLength(1);
    expect(result.current.speakingId).toBeNull();

    act(() => result.current.toggle("a", "x", "ur"));
    act(() => result.current.toggle("b", "y", "en"));
    expect(spoken).toHaveLength(3);
    expect(spoken[2]?.voice?.lang).toBe("en-US");
    expect(result.current.speakingId).toBe("b");
    act(() => spoken[2]?.onend?.());
    expect(result.current.speakingId).toBeNull();
  });

  it("shows the unavailable message and speaks no other language when no voice exists", () => {
    const { synth } = installSynth([voice("en-US")]);
    const { result } = renderHook(() => useSpeechOutput());
    act(() => result.current.toggle("a", "علی", "ur"));
    expect(synth.speak).not.toHaveBeenCalled();
    expect(result.current.unavailableId).toBe("a");
    expect(translate("en", result.current.unavailableKey)).toMatch(/not available/);
  });

  it("marks the item unavailable on an engine error but not on its own cancel", () => {
    const { spoken } = installSynth([voice("en-US")]);
    const { result } = renderHook(() => useSpeechOutput());
    act(() => result.current.toggle("a", "x", "en"));
    act(() => spoken[0]?.onerror?.({ error: "synthesis-failed" }));
    expect(result.current).toMatchObject({ unavailableId: "a", speakingId: null });
    act(() => result.current.toggle("b", "y", "en"));
    act(() => spoken[1]?.onerror?.({ error: "interrupted" }));
    expect(result.current.unavailableId).toBe("a");
  });

  it("cancels speech on unmount", () => {
    const { synth } = installSynth([voice("en-US")]);
    const { result, unmount } = renderHook(() => useSpeechOutput());
    act(() => result.current.toggle("a", "x", "en"));
    const before = synth.cancel.mock.calls.length;
    unmount();
    expect(synth.cancel.mock.calls.length).toBe(before + 1);
  });
});

class FakeRecognizer implements Recognizer {
  static last: FakeRecognizer | null = null;
  lang = "";
  continuous = true;
  interimResults = true;
  maxAlternatives = 5;
  onresult: Recognizer["onresult"] = null;
  onerror: Recognizer["onerror"] = null;
  onend: Recognizer["onend"] = null;
  onspeechstart: Recognizer["onspeechstart"] = null;
  start = vi.fn();
  stop = vi.fn();
  abort = vi.fn();
  constructor() {
    FakeRecognizer.last = this;
  }
}

describe("useSpeechInput", () => {
  beforeEach(() => {
    FakeRecognizer.last = null;
  });
  afterEach(() => {
    delete win.SpeechRecognition;
    delete win.webkitSpeechRecognition;
  });

  it("listens in ur-PK for ur and roman and en-US for en", () => {
    expect([recognitionLang("ur"), recognitionLang("roman"), recognitionLang("en")]).toEqual([
      "ur-PK",
      "ur-PK",
      "en-US",
    ]);
  });

  it("maps the browser error codes to causes", () => {
    expect(mapRecognitionError("not-allowed")).toBe("denied");
    expect(mapRecognitionError("service-not-allowed")).toBe("denied");
    expect(mapRecognitionError("no-speech")).toBe("no_speech");
    expect(mapRecognitionError("network")).toBe("network");
    expect(mapRecognitionError("audio-capture")).toBe("failed");
    expect(mapRecognitionError("aborted")).toBeNull();
  });

  it("is unsupported without either constructor", () => {
    const { result } = renderHook(() => useSpeechInput("en", () => {}));
    expect(result.current.supported).toBe(false);
  });

  it("uses webkitSpeechRecognition and passes the transcript to the callback only", () => {
    win.webkitSpeechRecognition = FakeRecognizer;
    const got: string[] = [];
    const { result } = renderHook(() => useSpeechInput("roman", (t) => got.push(t)));
    expect(result.current.supported).toBe(true);
    act(() => result.current.start());
    const rec = FakeRecognizer.last!;
    expect(rec.lang).toBe("ur-PK");
    expect(rec.start).toHaveBeenCalled();
    expect(result.current.listening).toBe(true);
    act(() => rec.onresult?.({ results: [[{ transcript: "Ali ka kitna udhaar hai" }]] }));
    act(() => rec.onend?.());
    expect(got).toEqual(["Ali ka kitna udhaar hai"]);
    expect(result.current).toMatchObject({ listening: false, error: null });
  });

  it("stops with no_speech after 10 s of silence", () => {
    vi.useFakeTimers();
    win.SpeechRecognition = FakeRecognizer;
    const { result } = renderHook(() => useSpeechInput("en", () => {}));
    act(() => result.current.start());
    act(() => vi.advanceTimersByTime(NO_SPEECH_TIMEOUT_MS - 1));
    expect(result.current.listening).toBe(true);
    act(() => vi.advanceTimersByTime(1));
    expect(FakeRecognizer.last!.abort).toHaveBeenCalled();
    expect(result.current).toMatchObject({ listening: false, error: "no_speech", errorKey: "speech.inputNoSpeech" });
  });

  it("names the cause of a browser error and stops listening", () => {
    win.SpeechRecognition = FakeRecognizer;
    const { result } = renderHook(() => useSpeechInput("ur", () => {}));
    act(() => result.current.start());
    act(() => FakeRecognizer.last!.onerror?.({ error: "not-allowed" }));
    expect(result.current).toMatchObject({ listening: false, error: "denied", errorKey: "speech.inputDenied" });
    act(() => result.current.start());
    act(() => FakeRecognizer.last!.onerror?.({ error: "network" }));
    expect(result.current.errorKey).toBe("speech.inputNetwork");
  });
});
