/** Public read-only share URL for a trip token. */
export function buildShareUrl(token: string): string {
  return `${window.location.origin}/share/${token}`;
}

/** Copy text to the clipboard, falling back to a prompt where it is unavailable. */
export async function copyToClipboard(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    window.prompt('Copy this share link', text);
  }
}
