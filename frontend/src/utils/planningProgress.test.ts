import { describe, expect, it } from 'vitest';

import type { PlanningProgress, StreamEvent } from '../types';
import {
  applyStreamEvent,
  completeProgress,
  createInitialProgress,
  getStatusLine,
  interruptProgress,
  showsPipeline,
} from './planningProgress';

const routerEvent = (fields: Partial<StreamEvent> = {}): StreamEvent => ({
  event: 'node_complete',
  node: 'router',
  ...fields,
});

const nodeEvent = (node: string): StreamEvent => ({
  event: 'node_complete',
  node,
});

const statuses = (progress: PlanningProgress) =>
  progress.tasks.map((task) => `${task.id}:${task.status}`);

/** Feeds events through the reducer in order, starting from the neutral state. */
const run = (...events: StreamEvent[]) =>
  events.reduce<PlanningProgress>(applyStreamEvent, createInitialProgress());

const initialPlanning = () =>
  routerEvent({
    intent_type: 'new_trip',
    needs_flights: true,
    needs_hotels: true,
    needs_weather: true,
    needs_itinerary: true,
  });

describe('neutral state', () => {
  it('claims nothing before the router has classified the message', () => {
    const progress = createInitialProgress();

    expect(progress).toEqual({ phase: 'routing', tasks: [] });
    expect(showsPipeline(progress.phase)).toBe(false);
    expect(getStatusLine(progress.phase)).toBe('Understanding your request...');
  });

  it('shows the research card only for the planning pipeline', () => {
    expect(showsPipeline('planning')).toBe(true);
    expect(showsPipeline('routing')).toBe(false);
    expect(showsPipeline('advising')).toBe(false);
    expect(showsPipeline('quick_reply')).toBe(false);
  });
});

describe('quick replies', () => {
  it.each(['off_topic', 'needs_details'])(
    'never renders the research pipeline for %s',
    (intentType) => {
      const progress = run(
        routerEvent({ intent_type: intentType }),
        nodeEvent('quick_reply'),
        { event: 'complete' }
      );

      expect(progress).toEqual({ phase: 'quick_reply', tasks: [] });
      expect(getStatusLine(progress.phase)).toBe('Writing a quick reply...');
    }
  );

  it('ignores a research step that reports completion although it never ran', () => {
    const progress = run(routerEvent({ intent_type: 'off_topic' }), nodeEvent('flights'));

    expect(progress.tasks).toEqual([]);
  });
});

describe('general questions', () => {
  it('uses a status line instead of a pipeline for a general question', () => {
    const progress = run(
      routerEvent({
        intent_type: 'question',
        needs_flights: false,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: false,
      }),
      nodeEvent('advice')
    );

    expect(progress).toEqual({ phase: 'advising', tasks: [] });
    expect(getStatusLine(progress.phase)).toBe('Looking up local recommendations...');
  });
});

describe('planning pipeline', () => {
  it('lists the activated research steps and holds the itinerary behind the fan-in', () => {
    const progress = run(initialPlanning());

    expect(statuses(progress)).toEqual([
      'flights:in_progress',
      'hotels:in_progress',
      'weather:in_progress',
      'essentials:in_progress',
      'itinerary:pending',
    ]);
    expect(progress.tasks[3].label).toBe('Local Essentials');
    expect(progress.tasks[4].label).toBe('Itinerary & Trip Plan');
  });

  it('starts the itinerary once flights, hotels, and weather finish', () => {
    const progress = run(initialPlanning(), nodeEvent('flights'), nodeEvent('weather'));

    expect(progress.tasks[4].status).toBe('pending');

    const hotelsDone = applyStreamEvent(progress, nodeEvent('hotels'));
    expect(hotelsDone.tasks[3].status).toBe('in_progress');
    expect(hotelsDone.tasks[4].status).toBe('in_progress');

    const planned = applyStreamEvent(hotelsDone, nodeEvent('synthesize'));
    expect(planned.tasks.map((task) => task.status)).toEqual([
      'completed',
      'completed',
      'completed',
      'in_progress',
      'completed',
    ]);

    const finished = applyStreamEvent(planned, nodeEvent('essentials'));
    expect(finished.tasks.every((task) => task.status === 'completed')).toBe(true);
  });

  it('frees the itinerary regardless of the order the research steps finish in', () => {
    const progress = run(
      initialPlanning(),
      nodeEvent('weather'),
      nodeEvent('hotels'),
      nodeEvent('flights'),
      nodeEvent('essentials')
    );

    expect(statuses(progress)).toEqual([
      'flights:completed',
      'hotels:completed',
      'weather:completed',
      'essentials:completed',
      'itinerary:in_progress',
    ]);
  });

  it('starts the itinerary while essentials are still running', () => {
    const progress = run(
      initialPlanning(),
      nodeEvent('weather'),
      nodeEvent('hotels'),
      nodeEvent('flights')
    );

    expect(statuses(progress)).toEqual([
      'flights:completed',
      'hotels:completed',
      'weather:completed',
      'essentials:in_progress',
      'itinerary:in_progress',
    ]);

    const itineraryDone = applyStreamEvent(progress, nodeEvent('synthesize'));
    expect(statuses(itineraryDone)).toEqual([
      'flights:completed',
      'hotels:completed',
      'weather:completed',
      'essentials:in_progress',
      'itinerary:completed',
    ]);

    const essentialsDone = applyStreamEvent(itineraryDone, nodeEvent('essentials'));
    expect(essentialsDone.tasks.every((task) => task.status === 'completed')).toBe(true);
  });

  it('shows essentials and the itinerary for a refinement', () => {
    const progress = run(
      routerEvent({
        intent_type: 'edit_itinerary',
        needs_flights: false,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: true,
      }),
      nodeEvent('research'),
      nodeEvent('flights'),
      nodeEvent('hotels'),
      nodeEvent('weather')
    );

    expect(statuses(progress)).toEqual(['essentials:in_progress', 'itinerary:pending']);
    expect(progress.tasks[0].label).toBe('Local Essentials');

    const essentialsDone = applyStreamEvent(progress, nodeEvent('essentials'));
    expect(statuses(essentialsDone)).toEqual(['essentials:completed', 'itinerary:in_progress']);
  });

  it('shows only the itinerary for a refinement that reuses existing essentials', () => {
    const progress = run(
      routerEvent({
        intent_type: 'edit_itinerary',
        needs_flights: false,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: true,
        needs_essentials: false,
      }),
      nodeEvent('research'),
      nodeEvent('flights'),
      nodeEvent('hotels'),
      nodeEvent('weather')
    );

    expect(statuses(progress)).toEqual(['itinerary:in_progress']);
    expect(progress.tasks[0].label).toBe('Itinerary & Trip Plan');

    const planned = applyStreamEvent(progress, nodeEvent('synthesize'));
    expect(statuses(planned)).toEqual(['itinerary:completed']);
  });

  it('shows only the hotel step and a plan refresh after a stay change', () => {
    const progress = run(
      routerEvent({
        intent_type: 'change_hotels',
        needs_flights: false,
        needs_hotels: true,
        needs_weather: false,
        needs_itinerary: false,
      }),
      nodeEvent('flights'),
      nodeEvent('weather')
    );

    expect(statuses(progress)).toEqual(['hotels:in_progress', 'itinerary:pending']);
    expect(progress.tasks[1].label).toBe('Trip Plan');

    const hotelsDone = applyStreamEvent(progress, nodeEvent('hotels'));
    expect(statuses(hotelsDone)).toEqual(['hotels:completed', 'itinerary:in_progress']);

    const planned = applyStreamEvent(hotelsDone, nodeEvent('synthesize'));
    expect(planned.tasks[1].status).toBe('completed');
  });

  it('shows only the flight step after a transit change', () => {
    const progress = run(
      routerEvent({
        intent_type: 'change_transit',
        needs_flights: true,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: false,
      })
    );

    expect(statuses(progress)).toEqual(['flights:in_progress', 'itinerary:pending']);
  });

  it('keeps a single plan refresh when no research step is activated', () => {
    const progress = run(
      routerEvent({
        intent_type: 'change_transit',
        needs_flights: false,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: false,
      })
    );

    expect(statuses(progress)).toEqual(['itinerary:in_progress']);
    expect(progress.tasks[0].label).toBe('Trip Plan');
  });

  it('assumes the research steps run when an older backend sends no flags', () => {
    const progress = run(routerEvent({ intent_type: 'new_trip' }));

    expect(progress.tasks).toHaveLength(5);
    expect(progress.tasks[0].status).toBe('in_progress');
    expect(progress.tasks[4].status).toBe('pending');
  });

  it('falls back to the planning path for an unknown intent', () => {
    const progress = run(routerEvent({}));

    expect(progress.phase).toBe('planning');
    expect(progress.tasks).toHaveLength(5);
  });
});

describe('run settlement', () => {
  it('marks the running step as failed when the stream errors', () => {
    const progress = run(
      routerEvent({
        intent_type: 'new_trip',
        needs_flights: true,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: true,
      }),
      { event: 'error', error: 'quota exceeded' }
    );

    expect(statuses(progress)).toEqual([
      'flights:failed',
      'essentials:failed',
      'itinerary:pending',
    ]);
    expect(statuses(interruptProgress(progress))).toEqual(statuses(progress));
  });

  it('completes every step when the run finishes', () => {
    const progress = run(initialPlanning(), { event: 'complete' });

    expect(progress.tasks.every((task) => task.status === 'completed')).toBe(true);
  });

  it('is idempotent when asked to complete twice', () => {
    const once = completeProgress(run(initialPlanning()));

    expect(completeProgress(once)).toBe(once);
  });
});

describe('reducer purity', () => {
  it('does not mutate the state it is given', () => {
    const progress = run(initialPlanning());
    const snapshot = JSON.stringify(progress);

    applyStreamEvent(progress, nodeEvent('flights'));
    applyStreamEvent(progress, nodeEvent('synthesize'));

    expect(JSON.stringify(progress)).toBe(snapshot);
  });

  it('does not mutate the neutral state when routing', () => {
    const neutral = createInitialProgress();

    applyStreamEvent(neutral, routerEvent({ intent_type: 'off_topic' }));

    expect(neutral).toEqual({ phase: 'routing', tasks: [] });
  });
});
