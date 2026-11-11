import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { setTransportProvider, transportProvider } from "../api/registry";
import { currentImageResolver, setImageResolver } from "../api/urls";
import { demoBuild } from "../config/env";
import { DEMO_ASSET_URLS } from "../demo/assetUrls";
import { createDemoStore, type DemoStore } from "../demo/demoStore";
import { createDemoTransport, demoImageResolver } from "../demo/demoTransport";
import bundledFixture from "../demo/fixtures/demo-fixture.json";
import { validateFixture, type DemoFixture } from "../demo/validateFixture";
import { useLanguage } from "./LanguageProvider";

export type DemoSource = DemoFixture["source"];

/**
 * Demo Mode state (Requirement 20). While `on`, the shared ApiClient's
 * transport is the Demo_Adapter over an in-memory Demo_Store and image paths
 * resolve to bundled assets, so 0 requests leave the app.
 */
export interface DemoContextValue {
  on: boolean;
  /** `VITE_DEMO_MODE` is exactly `true`: Demo Mode cannot be left. */
  build: boolean;
  /** Provenance of the running fixture; null while off. */
  source: DemoSource | null;
  /** The last start failed fixture validation (Requirement 20.24). */
  failed: boolean;
  /** The running Demo_Store (in memory only); null while off. */
  store: DemoStore | null;
  /** Starts Demo Mode; returns the sample page id, or null when the fixture is invalid. */
  enter: () => string | null;
  /** Turns Demo Mode off and drops the Demo_Store (no-op in a demo build). */
  exit: () => void;
}

interface Session {
  fixture: DemoFixture;
  store: DemoStore;
  restore: () => void;
}

/**
 * Validates the fixture and installs a fresh Demo_Store, the Demo_Adapter and
 * the asset resolver. Nothing is installed when validation fails, so no
 * partly built store survives. `restore` puts back whatever was installed
 * before (the live transport, or a test transport).
 */
function startSession(raw: unknown, assets: Readonly<Record<string, string>>): Session | null {
  const result = validateFixture(raw, assets);
  if (!result.ok) return null;
  let store: DemoStore;
  try {
    store = createDemoStore(result.fixture);
  } catch {
    return null;
  }
  const transport = createDemoTransport(store, result.fixture);
  const previousTransport = transportProvider();
  const previousResolver = currentImageResolver();
  setTransportProvider(() => transport);
  setImageResolver(demoImageResolver(store, result.fixture, assets));
  return {
    fixture: result.fixture,
    store,
    restore: () => {
      setTransportProvider(previousTransport);
      setImageResolver(previousResolver);
    },
  };
}

const DemoContext = createContext<DemoContextValue | null>(null);

export interface DemoProviderProps {
  children: ReactNode;
  /** The Demo_Fixture; the bundled one by default (tests pass an invalid copy). */
  fixture?: unknown;
  /** Bundled asset URLs by file name. */
  assets?: Readonly<Record<string, string>>;
  /** Demo build flag; `isDemoBuild(VITE_DEMO_MODE)` by default. */
  build?: boolean;
}

export function DemoProvider({ children, fixture = bundledFixture, assets = DEMO_ASSET_URLS, build }: DemoProviderProps) {
  const isBuild = build ?? demoBuild();
  const { t } = useLanguage();
  const sessionRef = useRef<Session | null>(null);
  const [active, setActive] = useState<{ source: DemoSource } | null>(null);
  const [failed, setFailed] = useState(false);

  const stop = useCallback(() => {
    sessionRef.current?.restore();
    sessionRef.current = null;
  }, []);

  const begin = useCallback((): Session | null => {
    if (sessionRef.current !== null) return sessionRef.current;
    const session = startSession(fixture, assets);
    sessionRef.current = session;
    setFailed(session === null);
    setActive(session === null ? null : { source: session.fixture.source });
    return session;
  }, [fixture, assets]);

  // A demo build starts in Demo Mode. Layout effects run before any screen's
  // request effect, so no live request is made first. Unmounting restores the
  // earlier transport.
  useLayoutEffect(() => {
    if (isBuild) begin();
    return () => {
      stop();
      setActive(null);
    };
  }, [isBuild, begin, stop]);

  const enter = useCallback(() => begin()?.fixture.page.page_id ?? null, [begin]);

  const exit = useCallback(() => {
    if (isBuild) return;
    stop();
    setActive(null);
    setFailed(false);
  }, [isBuild, stop]);

  const on = active !== null;
  // Document title prefix (Requirement 20.8).
  useEffect(() => {
    if (!on) return;
    const base = document.title;
    document.title = `${t("demo.titlePrefix")} · ${base}`;
    return () => {
      document.title = base;
    };
  }, [on, t]);

  const store = on ? (sessionRef.current?.store ?? null) : null;
  const value = useMemo<DemoContextValue>(
    () => ({ on, build: isBuild, source: active?.source ?? null, failed, store, enter, exit }),
    [on, isBuild, active, failed, store, enter, exit],
  );
  return <DemoContext.Provider value={value}>{children}</DemoContext.Provider>;
}

export function useDemo(): DemoContextValue {
  const ctx = useContext(DemoContext);
  if (ctx === null) {
    throw new Error("useDemo must be used inside <DemoProvider>");
  }
  return ctx;
}
