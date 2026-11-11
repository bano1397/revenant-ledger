import { isApiError, networkError, type ApiError } from "../../api/errors";

/** Any rejection as an ApiError; a non-API failure is treated as no response. */
export function asApiError(error: unknown): ApiError {
  return isApiError(error) ? error : networkError(error);
}
