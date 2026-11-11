import { useEffect, useState } from "react";

/**
 * Owns one Blob object URL for `blob`. The URL is revoked in the effect
 * cleanup, so it is gone in the same step that unmounts the screen or
 * replaces the blob (Requirement 16.6).
 */
export function useObjectUrl(blob: Blob | null | undefined): string | undefined {
  const [url, setUrl] = useState<string | undefined>(undefined);
  useEffect(() => {
    if (!blob) {
      setUrl(undefined);
      return;
    }
    const created = URL.createObjectURL(blob);
    setUrl(created);
    return () => {
      URL.revokeObjectURL(created);
    };
  }, [blob]);
  return blob ? url : undefined;
}
