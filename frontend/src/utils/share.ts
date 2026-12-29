/** Public read-only share URL for a trip token. */
export function buildShareUrl(token: string): string {
  return `${window.location.origin}/share/${token}`;
}

/**
 * Copy text to the clipboard, falling back to a prompt where it is unavailable.
 * Returns true only when the copy (or the manual prompt) actually completed.
 */
export async function copyToClipboard(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const result = window.prompt('Copy this share link', text);
    return result !== null;
  }
}
