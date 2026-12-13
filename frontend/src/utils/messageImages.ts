import { ChatMessage, MessageImageAssignment } from '../types';
import { normalizeImageSubject } from './destinationImage';

/**
 * Walk the transcript in order and give each new visual subject to the first
 * assistant message that introduces it.
 *
 * A plan owns its destination photo. A conversational answer owns its
 * image_query when the backend chose a non-'none' kind. Repeated subjects are
 * suppressed, so follow-ups about the same dish, place, or destination never
 * re-render the same photo.
 */
export function assignMessageImages(
  messages: ChatMessage[]
): Map<string, MessageImageAssignment> {
  const seen = new Set<string>();
  const assignments = new Map<string, MessageImageAssignment>();

  for (const message of messages) {
    if (message.role !== 'assistant') continue;

    const data = message.data;
    if (!data) continue;

    const isPlan = data.response_type !== 'conversation' && Boolean(data.plan);
    const subject = isPlan
      ? (data.plan?.destination_title || data.destination || '').trim()
      : (data.image_query || '').trim();
    const kind = isPlan
      ? 'destination'
      : data.image_kind && data.image_kind !== 'none'
      ? data.image_kind
      : null;

    if (!subject || !kind) continue;

    const key = normalizeImageSubject(subject);
    if (seen.has(key)) continue;

    seen.add(key);
    assignments.set(message.id, { subject, kind });
  }

  return assignments;
}
