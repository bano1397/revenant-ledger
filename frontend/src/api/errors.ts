/**
 * Api_Error and error normalisation (Requirements 2.2, 2.3, 2.4, 2.6).
 *
 * Every failed request becomes an ApiError at the API_Client boundary, so
 * screens handle one type. Client-side codes: NETWORK_ERROR (no response,
 * timeout, unreadable body), HTTP_ERROR (non-2xx without the Backend error
 * shape, or a 2xx body that fails its schema) and VALIDATION_ERROR (a bad
 * value caught before any request is sent).
 */

export interface RejectedFile {
  position: number;
  error_code: string;
  page_id?: string | null;
}

export interface ApiErrorFields {
  error_code: string;
  http_status?: number;
  message: string;
  message_ur?: string;
  page_id?: string;
  retry_after_seconds?: number;
  missing_fields?: string[];
  rejected_files?: RejectedFile[];
  reminder_id?: string;
  balance_paisa?: number;
}

export class ApiError extends Error implements ApiErrorFields {
  readonly error_code: string;
  // `declare` emits no class field, so an absent value is an absent key.
  declare readonly http_status?: number;
  declare readonly message_ur?: string;
  declare readonly page_id?: string;
  declare readonly retry_after_seconds?: number;
  declare readonly missing_fields?: string[];
  declare readonly rejected_files?: RejectedFile[];
  declare readonly reminder_id?: string;
  declare readonly balance_paisa?: number;
  /** Items loaded before a paging error (set by `loadAll`). */
  declare partial?: unknown[];

  constructor(fields: ApiErrorFields, options?: { cause?: unknown }) {
    super(fields.message, options);
    this.name = "ApiError";
    this.error_code = fields.error_code;
    // Only defined keys are assigned, so `"http_status" in err` is meaningful.
    const optional = [
      "http_status",
      "message_ur",
      "page_id",
      "retry_after_seconds",
      "missing_fields",
      "rejected_files",
      "reminder_id",
      "balance_paisa",
    ] as const;
    for (const key of optional) {
      if (fields[key] !== undefined) Object.assign(this, { [key]: fields[key] });
    }
  }
}

export function isApiError(value: unknown): value is ApiError {
  return value instanceof ApiError;
}

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

const isWholeNumber = (v: unknown): v is number =>
  typeof v === "number" && Number.isSafeInteger(v) && v >= 0;

const isStringArray = (v: unknown): v is string[] =>
  Array.isArray(v) && v.every((x) => typeof x === "string");

function isRejectedFile(v: unknown): v is RejectedFile {
  if (!isRecord(v)) return false;
  const pageOk = v.page_id === undefined || v.page_id === null || typeof v.page_id === "string";
  return Number.isSafeInteger(v.position) && typeof v.error_code === "string" && pageOk;
}

/**
 * `retry_after_seconds` from the body when it is a non-negative whole number,
 * else the `Retry-After` header when it is one (F3: cross-origin the header
 * is usually unreadable, so it is best effort), else undefined.
 */
export function retryAfterFrom(body: unknown, header: string | null): number | undefined {
  if (isRecord(body) && isWholeNumber(body.retry_after_seconds)) return body.retry_after_seconds;
  if (header !== null) {
    const text = header.trim();
    if (/^[0-9]+$/.test(text)) {
      const value = Number(text);
      if (Number.isSafeInteger(value)) return value;
    }
  }
  return undefined;
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return undefined;
  }
}

/** Build the ApiError for a non-2xx response. */
export function normaliseError(status: number, bodyText: string, retryAfterHeader: string | null): ApiError {
  const body = parseJson(bodyText);
  const retry_after_seconds = retryAfterFrom(body, retryAfterHeader);
  if (!isRecord(body) || typeof body.error_code !== "string" || typeof body.message !== "string") {
    return new ApiError({ error_code: "HTTP_ERROR", http_status: status, message: `HTTP ${status}`, retry_after_seconds });
  }
  const pick = <T>(key: string, ok: (v: unknown) => v is T): T | undefined => (ok(body[key]) ? (body[key] as T) : undefined);
  const isString = (v: unknown): v is string => typeof v === "string";
  const rejected = body.rejected_files;
  return new ApiError({
    error_code: body.error_code,
    http_status: status,
    message: body.message,
    message_ur: pick("message_ur", isString),
    page_id: pick("page_id", isString),
    retry_after_seconds,
    missing_fields: pick("missing_fields", isStringArray),
    rejected_files: Array.isArray(rejected) && rejected.every(isRejectedFile) ? rejected : undefined,
    reminder_id: pick("reminder_id", isString),
    balance_paisa: pick("balance_paisa", (v): v is number => typeof v === "number" && Number.isSafeInteger(v)),
  });
}

/** No response, a timeout, or a body that is not the JSON it must be (Requirement 2.4). */
export function networkError(cause?: unknown): ApiError {
  return new ApiError({ error_code: "NETWORK_ERROR", message: "Network failure" }, { cause });
}

/** A value rejected before any request is sent (Requirement 2.8). */
export function clientValidationError(field: string): ApiError {
  return new ApiError({ error_code: "VALIDATION_ERROR", message: `Field '${field}' is invalid` });
}

/** A 2xx body that does not match its schema: a drift signal, shown with generic text. */
export function responseShapeError(status: number, cause?: unknown): ApiError {
  return new ApiError(
    { error_code: "HTTP_ERROR", http_status: status, message: "Response did not match the expected shape" },
    { cause },
  );
}
