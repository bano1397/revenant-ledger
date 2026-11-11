import { useCallback, useEffect, useRef, useState } from "react";
import { reminders } from "../../api/endpoints";
import type { Reminder } from "../../api/schemas";
import { resolveImageUrl } from "../../api/urls";
import { Button, BUTTON_BASE, BUTTON_PRIMARY_SIZE, FOCUS_RING } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { RupeeText } from "../../components/RupeeText";
import { classifyShareError, decideShare } from "../../lib/shareDecision";
import { useDemo } from "../../state/DemoProvider";
import { useLanguage } from "../../state/LanguageProvider";
import { DemoShareDialog } from "./DemoShareDialog";
import { browserShareEnv, downloadBlob, mayShareFiles, openShareLink, proofFile } from "./shareReminder";

export interface ApprovedScreenProps {
  reminder: Reminder;
}

type Proof = { state: "none" } | { state: "loading" } | { state: "ready"; file: File } | { state: "failed" };

/**
 * Approved (or discarded) reminder (Requirements 13.13 to 13.20, 13.23,
 * 13.24, 16.2, 16.11). The app never sends anything itself: the shopkeeper
 * shares through the device share sheet or opens the Backend `share_link`.
 * The proof is fetched into a `File` on mount so `navigator.share` can run
 * inside the tap; the file lives in memory only.
 */
export function ApprovedScreen({ reminder }: ApprovedScreenProps) {
  const { t } = useLanguage();
  const { on: demoOn } = useDemo();
  const [demoDialog, setDemoDialog] = useState(false);
  const closeDemoDialog = useCallback(() => setDemoDialog(false), []);
  const approved = reminder.status === "approved";
  const share = reminder.share;
  const proofUrl = share.proof_url;
  const id = reminder.reminder_id;
  const [proof, setProof] = useState<Proof>(() => ({ state: approved && proofUrl !== null ? "loading" : "none" }));
  const proofPromise = useRef<Promise<File | null> | null>(null);
  const [sharing, setSharing] = useState(false);
  const [shareFailed, setShareFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    if (!approved || proofUrl === null) return;
    const ctrl = new AbortController();
    const promise = reminders.getProofBlob(id, false, { signal: ctrl.signal }).then(
      (blob) => {
        const file = proofFile(blob, share);
        if (!ctrl.signal.aborted) setProof({ state: "ready", file });
        return file;
      },
      () => {
        if (!ctrl.signal.aborted) setProof({ state: "failed" });
        return null;
      },
    );
    proofPromise.current = promise;
    return () => {
      ctrl.abort();
      proofPromise.current = null;
    };
  }, [approved, id, proofUrl, share]);

  const link = share.share_link;

  function shareFile(file: File) {
    const env = browserShareEnv();
    if (decideShare(share, env, file) === "wa_link") {
      if (link !== null) openShareLink(link);
      return;
    }
    setSharing(true);
    env.share!({ text: share.share_text ?? reminder.message_text, files: [file] }).then(
      () => {
        if (mounted.current) setSharing(false);
      },
      (err: unknown) => {
        if (!mounted.current) return;
        setSharing(false);
        if (classifyShareError(err) === "failed") setShareFailed(true);
      },
    );
  }

  function onSend() {
    setShareFailed(false);
    // Demo Mode: an in-app dialog only; no link, no share sheet (Requirement 20.22).
    if (demoOn) {
      setDemoDialog(true);
      return;
    }
    if (proofUrl === null || !mayShareFiles(browserShareEnv())) {
      if (link !== null) openShareLink(link);
      return;
    }
    if (proof.state === "ready") return shareFile(proof.file);
    if (proof.state === "failed" || proofPromise.current === null) return setShareFailed(true);
    // The file is not ready yet: wait for the same prefetch (Requirement 13.14).
    setSharing(true);
    void proofPromise.current.then((file) => {
      if (!mounted.current) return;
      setSharing(false);
      if (file === null) setShareFailed(true);
      else shareFile(file);
    });
  }

  async function onSave() {
    if (saving) return;
    setSaving(true);
    setSaveFailed(false);
    try {
      const blob = await reminders.getProofBlob(id, true);
      if (!mounted.current) return;
      downloadBlob(blob, share.proof_filename ?? "proof.png");
    } catch {
      if (mounted.current) setSaveFailed(true);
    } finally {
      if (mounted.current) setSaving(false);
    }
  }

  return (
    <div className="flex flex-col gap-4" data-reminder-screen="approved" data-status={reminder.status}>
      <h1 className="text-2xl font-bold">
        {t("reminders.approved.title")}: <IsolatedText text={reminder.customer_name} />
      </h1>
      <p className="flex items-center gap-2 text-base font-semibold" data-status-chip={reminder.status}>
        <Icon name={approved ? "success" : "reject"} size={20} />
        <span>{approved ? t("reminders.approved.status") : t("reminders.approved.statusDiscarded")}</span>
      </p>
      {approved && (
        <p className="flex items-start gap-2 rounded-xl bg-night-800 p-4 text-base font-semibold" data-not-sent>
          <Icon name="info" size={24} className="mt-0.5 text-lantern-300" />
          <span>{t("reminders.approved.notSent")}</span>
        </p>
      )}
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-base">
        <dt className="text-paper-200">{t("reminders.draft.balance")}</dt>
        <dd className="font-semibold">
          <RupeeText paisa={reminder.balance_paisa} balance />
        </dd>
      </dl>
      <h2 className="text-xl font-semibold">{t("reminders.approved.finalText")}</h2>
      <p
        dir={reminder.direction}
        lang={reminder.language === "urdu" ? "ur" : "ur-Latn"}
        className="whitespace-pre-wrap break-words rounded-xl bg-night-800 p-4 text-start text-lg"
        data-final-text
      >
        {reminder.message_text}
      </p>
      {approved && proofUrl !== null && (
        <figure className="flex flex-col gap-2">
          <figcaption className="text-base font-semibold">{t("reminders.draft.proofHeading")}</figcaption>
          <img
            src={resolveImageUrl(proofUrl)}
            alt={t("reminders.draft.proofAlt")}
            className="max-h-96 w-full rounded-xl object-contain"
          />
        </figure>
      )}
      {approved && (
        <>
          {shareFailed && (
            <section role="alert" className="flex flex-col gap-3 rounded-2xl bg-night-800 p-4" data-share-failed>
              <p className="flex items-start gap-2 text-base font-semibold">
                <Icon name="alert" size={24} className="mt-0.5" />
                <span>{t("reminders.approved.shareFailed")}</span>
              </p>
              {link !== null && (
                <a
                  href={link}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={`${BUTTON_BASE} ${FOCUS_RING} border-2 border-night-600 bg-night-800 text-paper-50 hover:bg-night-700`}
                  data-action="open-link"
                >
                  <Icon name="share" size={24} />
                  <span>{t("reminders.approved.openLink")}</span>
                </a>
              )}
            </section>
          )}
          {saveFailed && (
            <p role="alert" className="flex items-start gap-2 text-base font-semibold" data-save-failed>
              <Icon name="alert" size={24} className="mt-0.5" />
              <span>{t("reminders.approved.saveFailed")}</span>
            </p>
          )}
          <div className="flex flex-wrap gap-3">
            <Button
              variant="primary"
              icon={sharing ? "loading" : "share"}
              label={t("reminders.approved.send")}
              aria-busy={sharing}
              disabled={sharing || (link === null && proofUrl === null)}
              data-action="send"
              onClick={onSend}
            />
            {proofUrl !== null && (
              <Button
                icon={saving ? "loading" : "download"}
                label={saving ? t("reminders.approved.saving") : t("reminders.approved.save")}
                aria-busy={saving}
                disabled={saving}
                className={BUTTON_PRIMARY_SIZE}
                data-action="save-proof"
                onClick={() => void onSave()}
              />
            )}
          </div>
        </>
      )}
      {approved && demoOn && demoDialog && <DemoShareDialog reminder={reminder} onClose={closeDemoDialog} />}
    </div>
  );
}
