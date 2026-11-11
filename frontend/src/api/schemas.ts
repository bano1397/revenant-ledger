import { z, type ZodType } from "zod";

// Response schemas mirroring backend/app/schemas/*.py.
// z.object strips unknown keys; a removed or retyped field fails parsing.

export const Paisa = z.number().int().safe();

export const Confidence = z.enum(["high", "medium", "low"]);
export const PageStatus = z.enum(["queued", "reading", "pending_read", "ready_for_review", "reviewed"]);
export const RowStatus = z.enum(["proposed", "confirmed", "rejected"]);
export const LinkStatus = z.enum(["unresolved", "auto_exact", "shopkeeper"]);
export const EntryType = z.enum(["udhaar", "jama"]);
export const EntryStatus = z.enum(["proposed", "confirmed"]);

const field = <T extends ZodType>(v: T) =>
  z.object({
    current: v.nullable(),
    ai: v.nullable(),
    confidence: Confidence,
    unclear: z.boolean(),
    edited: z.boolean(),
    raw_text: z.string().nullable(),
  });

export const RowFields = z.object({
  date: field(z.string()),
  customer: field(z.string()),
  item: field(z.string()),
  amount_paisa: field(Paisa),
  type: field(EntryType),
});

export const BBox = z.object({
  x_min: z.number(),
  y_min: z.number(),
  x_max: z.number(),
  y_max: z.number(),
});

export const MatchCandidate = z.object({
  customer_id: z.string(),
  customer_name: z.string(),
  score: z.number().int(),
  matched_string: z.string(),
  matched_via: z.enum(["name", "alias"]),
});

export const MatchResult = z.object({
  status: z.enum(["exact", "probable", "ambiguous", "none"]),
  candidates: z.array(MatchCandidate),
  suggestion: z
    .object({ suggestion: z.literal("new_customer"), proposed_name: z.string() })
    .nullish(),
});

export const PageRow = z.object({
  row_id: z.string(),
  page_id: z.string(),
  line_number: z.number().int(),
  status: RowStatus,
  fields: RowFields,
  bbox: BBox,
  crop_url: z.string(),
  warnings: z.array(z.string()),
  missing_fields: z.array(z.string()),
  complete: z.boolean(),
  eligible_for_confirm_all: z.boolean(),
  customer_link: z.object({
    customer_id: z.string().nullable(),
    customer_name: z.string().nullable(),
    link_status: LinkStatus,
  }),
  match: MatchResult.nullable(),
  entry_id: z.string().nullable(),
  entry_status: EntryStatus.nullable(),
  duplicate_of_entry_ids: z.array(z.string()),
});

export const Notice = z.object({ code: z.string(), message: z.string(), message_ur: z.string() });

export const RowEditResponse = PageRow.extend({ notices: z.array(Notice).default([]) });

export const Arithmetic = z.object({
  written_total_paisa: Paisa,
  computed_total_paisa: Paisa,
  difference_paisa: Paisa,
  mismatch: z.boolean(),
  excluded_row_count: z.number().int(),
});

export const Page = z.object({
  page_id: z.string(),
  status: PageStatus,
  page_number: z.number().int().nullable(),
  year: z.number().int().nullable(),
  import_batch_id: z.string().nullable(),
  schema_name: z.string().nullable(),
  model_used: z.string().nullable(),
  fallback_used: z.boolean(),
  models_tried: z.array(z.string()),
  arithmetic: Arithmetic.nullable(),
  warnings: z.array(z.string()),
  last_error_code: z.string().nullable(),
  read_attempts: z.number().int(),
  row_counts: z.record(z.string(), z.number().int()),
  created_at: z.string(),
});

export const PageWithRows = Page.extend({ rows: z.array(PageRow) });

export const paginated = <T extends ZodType>(item: T) =>
  z.object({
    items: z.array(item),
    total: z.number().int(),
    limit: z.number().int(),
    offset: z.number().int(),
  });

export const CustomerActionResponse = z.object({
  row: PageRow,
  customer_id: z.string(),
  customer_created: z.boolean(),
  alias_saved: z.boolean(),
});

export const ConfirmAllResponse = z.object({
  confirmed: z.array(z.string()),
  skipped: z.array(z.object({ row_id: z.string(), reason: z.string() })),
  confirmed_count: z.number().int(),
  skipped_count: z.number().int(),
});

export const Customer = z.object({
  id: z.string(),
  name: z.string(),
  created_at: z.string(),
  deleted: z.boolean(),
});

export const Entry = z.object({
  id: z.string(),
  customer_id: z.string(),
  amount_paisa: Paisa,
  entry_type: EntryType,
  entry_date: z.string(),
  source: z.string(),
  status: EntryStatus,
  notes: z.string().nullable(),
  deleted: z.boolean(),
  created_at: z.string(),
  confidence_amount: Confidence.nullable(),
  confidence_type: Confidence.nullable(),
  confidence_date: Confidence.nullable(),
});

export const Balance = z.object({
  customer_id: z.string(),
  customer_name: z.string(),
  balance_paisa: Paisa,
  is_advance: z.boolean(),
  days_overdue: z.number().int(),
  oldest_unpaid_date: z.string().nullable(),
});

export const MonthlySummary = z.object({
  year: z.number().int(),
  month: z.number().int(),
  customer_id: z.string().nullable(),
  udhaar_total_paisa: Paisa,
  jama_total_paisa: Paisa,
  net_change_paisa: Paisa,
  total_outstanding_paisa: Paisa,
});

export const AuditRecord = z.object({
  id: z.string(),
  action_type: z.string(),
  record_id: z.string(),
  record_type: z.string(),
  actor: z.string(),
  timestamp: z.string(),
  snapshot_before: z.string().nullable(),
  snapshot_after: z.string().nullable(),
});

export const ImportStatus = z.enum(["processing", "completed", "completed_with_errors"]);

export const Import = z.object({
  import_id: z.string(),
  status: ImportStatus,
  year: z.number().int().nullable(),
  created_at: z.string(),
  counts: z.record(z.string(), z.number().int()),
  pages: z.array(
    z.object({
      page_id: z.string(),
      page_number: z.number().int(),
      status: PageStatus,
      last_error_code: z.string().nullable(),
    }),
  ),
  rejected_files: z.array(
    z.object({
      position: z.number().int(),
      error_code: z.string(),
      page_id: z.string().nullable(),
    }),
  ),
});

export const Totals = z.object({
  written_total_paisa: Paisa.nullable(),
  computed_total_paisa: Paisa.nullable(),
  difference_paisa: Paisa.nullable(),
  excluded_row_count: z.number().int().nullable(),
  status: z.enum(["match", "mismatch", "no_written_total", "not_read"]),
});

export const Gap = z.object({
  customer_key: z.string(),
  display_name: z.string(),
  customer_id: z.string().nullable(),
  gap_days: z.number().int(),
  last_jama_date: z.string().nullable(),
  outstanding_paisa: Paisa,
});

export const Occurrence = z.object({
  page_id: z.string(),
  page_number: z.number().int().nullable(),
  line_number: z.number().int(),
  row_id: z.string(),
});

export const Duplicate = z.object({
  customer_key: z.string(),
  amount_paisa: Paisa,
  type: EntryType,
  date: z.string(),
  occurrences: z.array(Occurrence),
});

export const AuditReport = z.object({
  page_id: z.string(),
  page_number: z.number().int().nullable(),
  import_id: z.string(),
  revision: z.number().int(),
  generated_at: z.string(),
  reference_date: z.string().nullable(),
  model_used: z.string().nullable(),
  totals: Totals,
  suspicious_gaps: z.array(Gap),
  duplicate_lines: z.array(Duplicate),
});

export const RegenerateReports = z.object({
  import_id: z.string(),
  reference_date: z.string().nullable(),
  reports: z.array(AuditReport),
});

export const ReminderSettings = z.object({
  customer_id: z.string(),
  do_not_remind: z.boolean(),
  phone: z.string().nullable(),
  has_phone: z.boolean(),
});

export const Share = z.object({
  share_link: z.string().nullable(),
  share_text: z.string().nullable(),
  proof_url: z.string().nullable(),
  proof_filename: z.string().nullable(),
  proof_content_type: z.literal("image/png").nullable(),
});

export const Reminder = z.object({
  reminder_id: z.string(),
  customer_id: z.string(),
  customer_name: z.string(),
  status: z.enum(["draft", "approved", "discarded"]),
  language: z.enum(["urdu", "roman_urdu"]),
  direction: z.enum(["rtl", "ltr"]),
  shop_name: z.string().nullable(),
  include_proof_note: z.boolean(),
  message_text: z.string(),
  balance_paisa: Paisa,
  oldest_unpaid_date: z.string(),
  days_overdue: z.number().int(),
  proof_available: z.boolean(),
  proof_url: z.string().nullable(),
  proof_filename: z.string().nullable(),
  share_link: z.string().nullable(),
  share: Share,
  approved_at: z.string().nullable(),
  delivery: z.literal("manual_share").nullable(),
  created_at: z.string(),
});

export const Candidate = z.object({
  customer_id: z.string(),
  customer_name: z.string(),
  balance_paisa: Paisa,
  oldest_unpaid_date: z.string(),
  days_overdue: z.number().int(),
  has_phone: z.boolean(),
  do_not_remind: z.boolean(),
  proof_available: z.boolean(),
  last_approved_at: z.string().nullable(),
  open_draft_id: z.string().nullable(),
});

export const TopOverdueItem = z.object({
  customer_id: z.string(),
  customer_name: z.string(),
  balance_paisa: Paisa,
  days_overdue: z.number().int(),
  oldest_unpaid_date: z.string(),
});

export const QueryAnswer = z.object({
  intent: z.object({
    kind: z.enum(["customer_balance", "total_outstanding", "top_overdue", "unknown"]),
    customer_name: z.string().nullish(),
  }),
  parser_used: z.enum(["gemini", "fallback"]),
  match_status: z.enum(["exact", "probable", "ambiguous", "none"]).nullish(),
  answer_language: z.enum(["urdu", "roman_urdu", "english"]),
  direction: z.enum(["rtl", "ltr"]),
  answer_text: z.string(),
  message_ur: z.string().nullish(),
  candidates: z.array(MatchCandidate).default([]),
  customer_id: z.string().nullish(),
  customer_name: z.string().nullish(),
  balance_paisa: Paisa.nullish(),
  is_advance: z.boolean().nullish(),
  days_overdue: z.number().int().nullish(),
  oldest_unpaid_date: z.string().nullish(),
  total_outstanding_paisa: Paisa.nullish(),
  customer_count: z.number().int().nullish(),
  items: z.array(TopOverdueItem).default([]),
});

export type Confidence = z.infer<typeof Confidence>;
export type PageStatus = z.infer<typeof PageStatus>;
export type RowStatus = z.infer<typeof RowStatus>;
export type LinkStatus = z.infer<typeof LinkStatus>;
export type EntryType = z.infer<typeof EntryType>;
export type RowFields = z.infer<typeof RowFields>;
export type BBox = z.infer<typeof BBox>;
export type MatchCandidate = z.infer<typeof MatchCandidate>;
export type MatchResult = z.infer<typeof MatchResult>;
export type PageRow = z.infer<typeof PageRow>;
export type Notice = z.infer<typeof Notice>;
export type RowEditResponse = z.infer<typeof RowEditResponse>;
export type Arithmetic = z.infer<typeof Arithmetic>;
export type Page = z.infer<typeof Page>;
export type PageWithRows = z.infer<typeof PageWithRows>;
export type Paginated<T> = { items: T[]; total: number; limit: number; offset: number };
export type CustomerActionResponse = z.infer<typeof CustomerActionResponse>;
export type ConfirmAllResponse = z.infer<typeof ConfirmAllResponse>;
export type Customer = z.infer<typeof Customer>;
export type Entry = z.infer<typeof Entry>;
export type Balance = z.infer<typeof Balance>;
export type MonthlySummary = z.infer<typeof MonthlySummary>;
export type AuditRecord = z.infer<typeof AuditRecord>;
export type Import = z.infer<typeof Import>;
export type Totals = z.infer<typeof Totals>;
export type Gap = z.infer<typeof Gap>;
export type Duplicate = z.infer<typeof Duplicate>;
export type Occurrence = z.infer<typeof Occurrence>;
export type AuditReport = z.infer<typeof AuditReport>;
export type RegenerateReports = z.infer<typeof RegenerateReports>;
export type ReminderSettings = z.infer<typeof ReminderSettings>;
export type Share = z.infer<typeof Share>;
export type Reminder = z.infer<typeof Reminder>;
export type Candidate = z.infer<typeof Candidate>;
export type QueryAnswer = z.infer<typeof QueryAnswer>;
