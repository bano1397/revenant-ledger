import { useContext, useEffect, useRef } from "react";
import { UNSAFE_DataRouterContext, useBlocker, type BlockerFunction } from "react-router-dom";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { useLanguage } from "../../state/LanguageProvider";
import { useReview } from "./ReviewContext";

/** Ask before closing or reloading the tab while an edit is typed but not saved. */
function useBeforeUnloadGuard(active: boolean) {
  useEffect(() => {
    if (!active) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      // Older browsers need a non-undefined returnValue to show their prompt.
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [active]);
}

/** In-app navigation and browser back, through the data router's `useBlocker`. */
function RouterBlocker({ active }: { active: boolean }) {
  const { t } = useLanguage();
  const shouldBlock: BlockerFunction = ({ currentLocation, nextLocation }) =>
    active &&
    (currentLocation.pathname !== nextLocation.pathname || currentLocation.search !== nextLocation.search);
  const blocker = useBlocker(shouldBlock);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const blocked = blocker.state === "blocked";
  useEffect(() => {
    if (blocked) dialogRef.current?.querySelector<HTMLButtonElement>("[data-leave-stay]")?.focus();
  }, [blocked]);
  // The last typed edit was saved or cancelled while the prompt was open: nothing to lose.
  useEffect(() => {
    if (blocked && !active) blocker.proceed?.();
  }, [blocked, active, blocker]);
  if (!blocked) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-night-950/80 p-4">
      <div
        ref={dialogRef}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="review-leave-title"
        aria-describedby="review-leave-body"
        data-leave-prompt="true"
        className="flex w-full max-w-md flex-col gap-4 rounded-2xl border-2 border-lantern-400 bg-night-800 p-5 text-paper-50"
        onKeyDown={(e) => {
          if (e.key === "Escape") blocker.reset?.();
        }}
      >
        <h2 id="review-leave-title" className="flex items-center gap-2 text-xl font-bold">
          <Icon name="warning" />
          <span>{t("review.leave.title")}</span>
        </h2>
        <p id="review-leave-body">{t("review.leave.body")}</p>
        <div className="flex flex-wrap gap-3">
          <Button
            data-leave-stay="true"
            icon="edit"
            variant="primary"
            label={t("review.leave.stay")}
            onClick={() => blocker.reset?.()}
          />
          <Button icon="reject" variant="danger" label={t("review.leave.leave")} onClick={() => blocker.proceed?.()} />
        </div>
      </div>
    </div>
  );
}

/**
 * Unsaved-edit guard of the Page Review screen (Requirement 17.9). The dirty
 * flag is the row context's `state.dirty`. `beforeunload` always applies;
 * `useBlocker` needs a data router (the App uses `createBrowserRouter`), so
 * under a plain `<Router>` only the tab-close prompt is active.
 */
export function UnsavedEditGuard() {
  const { state } = useReview();
  const active = state.dirty.size > 0;
  const dataRouter = useContext(UNSAFE_DataRouterContext);
  useBeforeUnloadGuard(active);
  return dataRouter === null ? null : <RouterBlocker active={active} />;
}
