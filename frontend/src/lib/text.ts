/**
 * Backend text (customer names, items, reminder messages) is shown exactly as
 * returned: no trimming, no case change, no transliteration (Requirement 4.13).
 * This is the single display step for such values and is the identity.
 */
export function displayText(s: string): string {
  return s;
}
