import {
  ChatMessage,
  ImageKind,
  MessageImageAssignment,
  TravelSuccessResponse,
} from '../types';
import { normalizeImageSubject } from './destinationImage';

/**
 * The image_query/image_kind pair, when the backend chose a usable subject.
 */
function imageIntent(
  data: TravelSuccessResponse
): { subject: string; kind: Exclude<ImageKind, 'none'> } | null {
  const subject = (data.image_query || '').trim();
  const kind = data.image_kind;

  if (!subject || !kind || kind === 'none') return null;

  return { subject, kind };
}

/**
 * Walk the transcript in order and give each new visual subject to the first
 * assistant message that introduces it.
 *
 * A plan owns its destination hero. When a later plan edit introduces a new
 * day-trip place, that place gets an inline postcard instead of replacing the
 * destination hero. Conversational answers own their own inline topic photo.
 *
 * Repeated subjects are suppressed, so follow-ups about the same dish, place,
 * or destination never re-render the same photo.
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

    if (isPlan) {
      const destination = (data.plan?.destination_title || data.destination || '').trim();

      if (destination) {
        const key = normalizeImageSubject(destination);
        if (!seen.has(key)) {
          seen.add(key);
          assignments.set(message.id, {
            subject: destination,
            kind: 'destination',
            placement: 'hero',
          });
          continue;
        }
      }
    }

    const inline = imageIntent(data);
    if (!inline) continue;

    const key = normalizeImageSubject(inline.subject);
    if (seen.has(key)) continue;

    seen.add(key);
    assignments.set(message.id, { ...inline, placement: 'inline' });
  }

  return assignments;
}
