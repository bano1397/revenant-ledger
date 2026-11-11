import { isApiError, networkError, type ApiError } from "../../api/errors";

/** The Api_Error to show for a failed request; anything else counts as a network failure. */
export function asApiError(error: unknown): ApiError {
  return isApiError(error) ? error : networkError(error);
}
