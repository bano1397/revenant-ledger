/**
 * Integer FIFO balances for Demo Mode (Requirement 20.20).
 *
 * A line-by-line mirror of `backend/app/services/balance.py`:
 * - udhaar entries are sorted by (entry_date ASC, amount DESC, notes ASC with
 *   null last, source ASC), compared by Unicode code point as Python does;
 * - balance = total udhaar - total jama, by integer addition only;
 * - the oldest unpaid entry is the first udhaar not fully covered by the
 *   total jama, and exists only when the balance is positive;
 * - days overdue are whole days from `oldest_unpaid_date` to the fixture's
 *   `reference_date` (never the device clock), at least 0.
 *
 * The caller passes confirmed, non-deleted entries (`confirmedEntries`).
 */
import type { Balance, Entry } from "../api/schemas";

export type FifoEntry = Pick<Entry, "amount_paisa" | "entry_type" | "entry_date" | "notes" | "source">;

export interface FifoSummary<E extends FifoEntry = FifoEntry> {
  balance_paisa: number;
  /** `null` when the balance is not positive. */
  oldest_unpaid: E | null;
}

/** Python `str` ordering: compare by code point, not by UTF-16 unit. */
export function compareCodePoints(a: string, b: string): number {
  if (a === b) return 0;
  const ca = Array.from(a);
  const cb = Array.from(b);
  const n = Math.min(ca.length, cb.length);
  for (let i = 0; i < n; i += 1) {
    const x = ca[i].codePointAt(0) as number;
    const y = cb[i].codePointAt(0) as number;
    if (x !== y) return x < y ? -1 : 1;
  }
  return ca.length === cb.length ? 0 : ca.length < cb.length ? -1 : 1;
}

/** Throws unless `value` is a safe integer, so no float ever enters a sum. */
export function requirePaisa(value: unknown, what = "amount_paisa"): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value)) {
    throw new RangeError(`${what} must be a safe integer number of paisa`);
  }
  return value;
}

/** Integer addition of paisa amounts; the total must stay a safe integer. */
export function sumPaisa(amounts: Iterable<number>): number {
  let total = 0;
  for (const amount of amounts) total = requirePaisa(total + requirePaisa(amount), "paisa total");
  return total;
}

/** `_sort_key` of balance.py: (entry_date, -amount_paisa, notes is None, notes or "", source). */
export function compareUdhaar(a: FifoEntry, b: FifoEntry): number {
  return (
    compareCodePoints(a.entry_date, b.entry_date) ||
    Math.sign(b.amount_paisa - a.amount_paisa) ||
    Number(a.notes === null) - Number(b.notes === null) ||
    compareCodePoints(a.notes ?? "", b.notes ?? "") ||
    compareCodePoints(a.source, b.source)
  );
}

/** `fifo_summary`: pure FIFO over confirmed, non-deleted entries. */
export function fifoSummary<E extends FifoEntry>(entries: readonly E[]): FifoSummary<E> {
  const udhaars = entries.filter((e) => e.entry_type === "udhaar").sort(compareUdhaar);
  const totalUdhaar = sumPaisa(udhaars.map((e) => e.amount_paisa));
  const totalJama = sumPaisa(entries.filter((e) => e.entry_type === "jama").map((e) => e.amount_paisa));
  const balance = requirePaisa(totalUdhaar - totalJama, "balance_paisa");
  if (balance <= 0) return { balance_paisa: balance, oldest_unpaid: null };
  let remaining = totalJama;
  for (const u of udhaars) {
    if (remaining >= u.amount_paisa) remaining -= u.amount_paisa;
    else return { balance_paisa: balance, oldest_unpaid: u };
  }
  return { balance_paisa: balance, oldest_unpaid: null };
}

const DAY_MS = 86_400_000;

function utcDay(iso: string): number {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (m === null) throw new RangeError(`not an ISO date: ${iso}`);
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])) / DAY_MS;
}

/** Whole days from `fromIso` to `toIso` (both `YYYY-MM-DD`), never negative. */
export function daysOverdue(fromIso: string, toIso: string): number {
  return Math.max(0, utcDay(toIso) - utcDay(fromIso));
}

/** `record_from_summary`, with `referenceDate` in place of `date.today()`. */
export function balanceRecord(
  customerId: string,
  customerName: string,
  summary: FifoSummary,
  referenceDate: string,
): Balance {
  const oldestDate = summary.oldest_unpaid?.entry_date ?? null;
  return {
    customer_id: customerId,
    customer_name: customerName,
    balance_paisa: summary.balance_paisa,
    is_advance: summary.balance_paisa < 0,
    days_overdue: oldestDate === null ? 0 : daysOverdue(oldestDate, referenceDate),
    oldest_unpaid_date: oldestDate,
  };
}

/** Entries that count for a balance: confirmed and not deleted. */
export function confirmedEntries<E extends Pick<Entry, "status" | "deleted">>(entries: readonly E[]): E[] {
  return entries.filter((e) => e.status === "confirmed" && !e.deleted);
}

/** `GET /balances` order: most overdue first, then customer name, then id. */
export function compareBalances(a: Balance, b: Balance): number {
  return (
    b.days_overdue - a.days_overdue ||
    compareCodePoints(a.customer_name, b.customer_name) ||
    compareCodePoints(a.customer_id, b.customer_id)
  );
}

/** Balances of every non-deleted customer, in `GET /balances` order. */
export function demoBalances(
  customers: readonly { id: string; name: string; deleted: boolean }[],
  entries: readonly Entry[],
  referenceDate: string,
): Balance[] {
  const counted = confirmedEntries(entries);
  return customers
    .filter((c) => !c.deleted)
    .map((c) =>
      balanceRecord(c.id, c.name, fifoSummary(counted.filter((e) => e.customer_id === c.id)), referenceDate),
    )
    .sort(compareBalances);
}
