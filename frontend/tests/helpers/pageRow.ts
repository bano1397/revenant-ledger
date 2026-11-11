import type { PageRow, RowFields } from "../../src/api/schemas";

type FieldOverrides = { [K in keyof RowFields]?: Partial<RowFields[K]> };

function clearField<V>(value: V | null): { current: V | null; ai: V | null; confidence: "high"; unclear: false; edited: false; raw_text: null } {
  return { current: value, ai: value, confidence: "high", unclear: false, edited: false, raw_text: null };
}

/** A Backend-shaped proposed Page_Row with every field clearly read, plus overrides. */
export function makeRow(fields: FieldOverrides = {}, rest: Partial<PageRow> = {}): PageRow {
  return {
    row_id: "r1",
    page_id: "p1",
    line_number: 1,
    status: "proposed",
    fields: {
      date: { ...clearField("2024-11-05"), ...fields.date },
      customer: { ...clearField("Ali"), ...fields.customer },
      item: { ...clearField("doodh"), ...fields.item },
      amount_paisa: { ...clearField(150_050), ...fields.amount_paisa },
      type: { ...clearField<"udhaar" | "jama">("udhaar"), ...fields.type },
    },
    bbox: { x_min: 0, y_min: 0, x_max: 1, y_max: 0.1 },
    crop_url: "/pages/p1/rows/r1/crop",
    warnings: [],
    missing_fields: [],
    complete: true,
    eligible_for_confirm_all: true,
    customer_link: { customer_id: "c1", customer_name: "Ali", link_status: "auto_exact" },
    match: null,
    entry_id: null,
    entry_status: null,
    duplicate_of_entry_ids: [],
    ...rest,
  };
}
