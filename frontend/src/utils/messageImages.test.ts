import { describe, expect, it } from 'vitest';

import { ChatMessage, TravelPlanPayload, TravelSuccessResponse } from '../types';
import { assignMessageImages } from './messageImages';

const planPayload = (title: string) =>
  ({ destination_title: title } as unknown as TravelPlanPayload);

const assistant = (
  id: string,
  data: Partial<TravelSuccessResponse>
): ChatMessage => ({
  id,
  role: 'assistant',
  content: '',
  timestamp: new Date(0),
  data: {
    success: true,
    thread_id: 'thread-1',
    answer: '',
    flight_results: '',
    hotel_results: '',
    weather_results: '',
    itinerary: '',
    llm_calls: 0,
    ...data,
  } as TravelSuccessResponse,
});

describe('assignMessageImages', () => {
  it('gives the plan hero to the first plan for a destination', () => {
    const assigned = assignMessageImages([
      assistant('plan-tokyo', {
        response_type: 'plan',
        destination: 'Tokyo',
        plan: planPayload('Tokyo'),
      }),
      assistant('plan-tokyo-edit', {
        response_type: 'plan',
        destination: 'Tokyo',
        plan: planPayload('Tokyo'),
      }),
      assistant('plan-lisbon', {
        response_type: 'plan',
        destination: 'Lisbon',
        plan: planPayload('Lisbon'),
      }),
    ]);

    expect(assigned.get('plan-tokyo')).toEqual({
      subject: 'Tokyo',
      kind: 'destination',
      placement: 'hero',
    });
    expect(assigned.has('plan-tokyo-edit')).toBe(false);
    expect(assigned.get('plan-lisbon')).toEqual({
      subject: 'Lisbon',
      kind: 'destination',
      placement: 'hero',
    });
  });

  it('shows a topic photo for a new conversational subject', () => {
    const assigned = assignMessageImages([
      assistant('plan-tokyo', {
        response_type: 'plan',
        destination: 'Tokyo',
        plan: planPayload('Tokyo'),
      }),
      assistant('food', {
        response_type: 'conversation',
        image_query: 'Vada pav',
        image_kind: 'food',
      }),
      assistant('landmark', {
        response_type: 'conversation',
        image_query: 'Gateway of India',
        image_kind: 'landmark',
      }),
    ]);

    expect(assigned.get('food')).toEqual({
      subject: 'Vada pav',
      kind: 'food',
      placement: 'inline',
    });
    expect(assigned.get('landmark')).toEqual({
      subject: 'Gateway of India',
      kind: 'landmark',
      placement: 'inline',
    });
  });

  it('shows an inline postcard when a plan edit introduces a new place', () => {
    const assigned = assignMessageImages([
      assistant('plan-tokyo', {
        response_type: 'plan',
        destination: 'Tokyo',
        plan: planPayload('Tokyo'),
        image_query: 'Tokyo',
        image_kind: 'destination',
      }),
      assistant('plan-nara', {
        response_type: 'plan',
        destination: 'Tokyo',
        plan: planPayload('Tokyo'),
        image_query: 'Nara',
        image_kind: 'destination',
      }),
      assistant('plan-nara-again', {
        response_type: 'plan',
        destination: 'Tokyo',
        plan: planPayload('Tokyo'),
        image_query: 'nara',
        image_kind: 'destination',
      }),
    ]);

    // The first plan keeps its destination hero, even if the backend also
    // returns a topic query for it.
    expect(assigned.get('plan-tokyo')).toEqual({
      subject: 'Tokyo',
      kind: 'destination',
      placement: 'hero',
    });

    // The edit's new place becomes an inline postcard.
    expect(assigned.get('plan-nara')).toEqual({
      subject: 'Nara',
      kind: 'destination',
      placement: 'inline',
    });

    // Repeating the same place is still suppressed.
    expect(assigned.has('plan-nara-again')).toBe(false);
  });

  it('suppresses repeated subjects and kind-none answers', () => {
    const assigned = assignMessageImages([
      assistant('plan-tokyo', {
        response_type: 'plan',
        destination: 'Tokyo',
        plan: planPayload('Tokyo'),
      }),
      assistant('food-1', {
        response_type: 'conversation',
        image_query: 'Vada pav',
        image_kind: 'food',
      }),
      assistant('food-2', {
        response_type: 'conversation',
        image_query: '  vada   pav ',
        image_kind: 'food',
      }),
      assistant('tokyo-question', {
        response_type: 'conversation',
        image_query: 'Tokyo',
        image_kind: 'destination',
      }),
      assistant('no-image', {
        response_type: 'conversation',
        image_query: 'Ramen',
        image_kind: 'none',
      }),
    ]);

    expect(assigned.get('food-1')).toBeDefined();
    expect(assigned.has('food-2')).toBe(false);
    expect(assigned.has('tokyo-question')).toBe(false);
    expect(assigned.has('no-image')).toBe(false);
  });

  it('ignores user messages and answers without image intent', () => {
    const assigned = assignMessageImages([
      {
        id: 'user-1',
        role: 'user',
        content: 'Plan a trip to Tokyo',
        timestamp: new Date(0),
      },
      assistant('plain-answer', {
        response_type: 'conversation',
        image_query: null,
        image_kind: 'none',
      }),
    ]);

    expect(assigned.size).toBe(0);
  });
});
