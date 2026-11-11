import type { RequestOptions } from "../client";
import { apiClient } from "../registry";
import { Candidate, Reminder, ReminderSettings, type Paginated } from "../schemas";
import { apiPath } from "../urls";

/** Reminder drafts support these two languages only. */
export type ReminderLanguage = "urdu" | "roman_urdu";

export interface DraftBody {
  customer_id: string;
  language: ReminderLanguage;
  shop_name?: string;
  include_proof_note: boolean;
}

export type ReminderSettingsBody = Partial<{ do_not_remind: boolean; phone: string | null }>;

export interface PageInput {
  limit?: number;
  offset?: number;
}

/** `GET /reminders/candidates` (Paginated). */
export function listCandidates(input: PageInput = {}, opts?: RequestOptions): Promise<Paginated<Candidate>> {
  return apiClient().getPage("/reminders/candidates", Candidate, { ...opts, query: { ...input } });
}

/** `POST /reminders/drafts` (201). */
export function createDraft(body: DraftBody, opts?: RequestOptions): Promise<Reminder> {
  return apiClient().send("POST", "/reminders/drafts", body, Reminder, opts);
}

export interface ListRemindersInput extends PageInput {
  status?: Reminder["status"];
  customerId?: string;
}

/** `GET /reminders` (Paginated, newest first). */
export function listReminders(input: ListRemindersInput = {}, opts?: RequestOptions): Promise<Paginated<Reminder>> {
  const { customerId, ...rest } = input;
  return apiClient().getPage("/reminders", Reminder, { ...opts, query: { ...rest, customer_id: customerId } });
}

/** `GET /reminders/{reminder_id}`. */
export function getReminder(reminderId: string, opts?: RequestOptions): Promise<Reminder> {
  return apiClient().get(apiPath`/reminders/${reminderId}`, Reminder, opts);
}

/** `PATCH /reminders/{reminder_id}`: edit the draft text. */
export function editReminder(reminderId: string, messageText: string, opts?: RequestOptions): Promise<Reminder> {
  return apiClient().send("PATCH", apiPath`/reminders/${reminderId}`, { message_text: messageText }, Reminder, opts);
}

/** `POST /reminders/{reminder_id}/discard`. */
export function discardReminder(reminderId: string, opts?: RequestOptions): Promise<Reminder> {
  return apiClient().send("POST", apiPath`/reminders/${reminderId}/discard`, undefined, Reminder, opts);
}

/** `POST /reminders/{reminder_id}/approve`. Nothing is sent to the customer; the shopkeeper shares it. */
export function approveReminder(reminderId: string, opts?: RequestOptions): Promise<Reminder> {
  return apiClient().send("POST", apiPath`/reminders/${reminderId}/approve`, undefined, Reminder, opts);
}

/** Path of `GET /reminders/{reminder_id}/proof` (also `share.proof_url`). */
export function proofPath(reminderId: string): string {
  return apiPath`/reminders/${reminderId}/proof`;
}

/** `GET /reminders/{reminder_id}/proof` as a Blob, for Web_Share files or a download. */
export function getProofBlob(reminderId: string, download = false, opts?: RequestOptions): Promise<Blob> {
  return apiClient().blob(proofPath(reminderId), { ...opts, query: { download: download ? "true" : undefined } });
}

/** `GET /customers/{customer_id}/reminder-settings`. */
export function getReminderSettings(customerId: string, opts?: RequestOptions): Promise<ReminderSettings> {
  return apiClient().get(apiPath`/customers/${customerId}/reminder-settings`, ReminderSettings, opts);
}

/** `PUT /customers/{customer_id}/reminder-settings`. */
export function putReminderSettings(
  customerId: string,
  body: ReminderSettingsBody,
  opts?: RequestOptions,
): Promise<ReminderSettings> {
  return apiClient().send("PUT", apiPath`/customers/${customerId}/reminder-settings`, body, ReminderSettings, opts);
}
