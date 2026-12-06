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
  node: 'router_agent',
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
    intent_type: 'initial_planning',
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
    expect(showsPipeline('guardrail')).toBe(false);
  });
});

describe('guardrail replies', () => {
  it.each(['out_of_scope', 'clarification_needed'])(
    'never renders the research pipeline for %s',
    (intentType) => {
      const progress = run(
        routerEvent({ intent_type: intentType }),
        nodeEvent('guardrail_agent'),
        { event: 'complete' }
      );

      expect(progress).toEqual({ phase: 'guardrail', tasks: [] });
      expect(getStatusLine(progress.phase)).toBe('Writing a quick reply...');
    }
  );

  it('ignores a scout that reports completion although it never ran', () => {
    const progress = run(routerEvent({ intent_type: 'out_of_scope' }), nodeEvent('flight_agent'));

    expect(progress.tasks).toEqual([]);
  });
});

describe('advisor answers', () => {
  it('uses a status line instead of a pipeline for a general question', () => {
    const progress = run(
      routerEvent({
        intent_type: 'general_question',
        needs_flights: false,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: false,
      }),
      nodeEvent('advisor_agent')
    );

    expect(progress).toEqual({ phase: 'advising', tasks: [] });
    expect(getStatusLine(progress.phase)).toBe('Looking up local recommendations...');
  });
});

describe('planning pipeline', () => {
  it('lists the activated scouts and holds the itinerary behind the fan-in', () => {
    const progress = run(initialPlanning());

    expect(statuses(progress)).toEqual([
      'flight_scout:in_progress',
      'stays_curator:in_progress',
      'climate_intel:in_progress',
      'journey_architect:pending',
    ]);
    expect(progress.tasks[3].label).toBe('Itinerary & Trip Plan');
  });

  it('releases the itinerary only when every scout has finished', () => {
    const progress = run(initialPlanning(), nodeEvent('flight_agent'), nodeEvent('weather_agent'));

    expect(progress.tasks[3].status).toBe('pending');

    const scoutsDone = applyStreamEvent(progress, nodeEvent('hotel_agent'));
    expect(scoutsDone.tasks[3].status).toBe('in_progress');

    const planned = applyStreamEvent(scoutsDone, nodeEvent('itinerary_agent'));
    expect(planned.tasks.map((task) => task.status)).toEqual([
      'completed',
      'completed',
      'completed',
      'completed',
    ]);
  });

  it('frees the itinerary regardless of the order the scouts finish in', () => {
    const progress = run(
      initialPlanning(),
      nodeEvent('weather_agent'),
      nodeEvent('hotel_agent'),
      nodeEvent('flight_agent')
    );

    expect(statuses(progress)).toEqual([
      'flight_scout:completed',
      'stays_curator:completed',
      'climate_intel:completed',
      'journey_architect:in_progress',
    ]);
  });

  it('shows a single itinerary step for a refinement', () => {
    const progress = run(
      routerEvent({
        intent_type: 'refine_itinerary',
        needs_flights: false,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: true,
      }),
      nodeEvent('scout_fanout'),
      nodeEvent('flight_agent'),
      nodeEvent('hotel_agent'),
      nodeEvent('weather_agent')
    );

    expect(statuses(progress)).toEqual(['journey_architect:in_progress']);
    expect(progress.tasks[0].label).toBe('Itinerary & Trip Plan');
  });

  it('shows only the hotel scout and a plan refresh after a stay change', () => {
    const progress = run(
      routerEvent({
        intent_type: 'update_accommodations',
        needs_flights: false,
        needs_hotels: true,
        needs_weather: false,
        needs_itinerary: false,
      }),
      nodeEvent('flight_agent'),
      nodeEvent('weather_agent')
    );

    expect(statuses(progress)).toEqual(['stays_curator:in_progress', 'journey_architect:pending']);
    expect(progress.tasks[1].label).toBe('Trip Plan');

    const hotelsDone = applyStreamEvent(progress, nodeEvent('hotel_agent'));
    expect(statuses(hotelsDone)).toEqual([
      'stays_curator:completed',
      'journey_architect:in_progress',
    ]);

    const planned = applyStreamEvent(hotelsDone, nodeEvent('itinerary_agent'));
    expect(planned.tasks[1].status).toBe('completed');
  });

  it('shows only the flight scout after a transit change', () => {
    const progress = run(
      routerEvent({
        intent_type: 'update_transit',
        needs_flights: true,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: false,
      })
    );

    expect(statuses(progress)).toEqual(['flight_scout:in_progress', 'journey_architect:pending']);
  });

  it('keeps a single plan refresh when no scout is activated', () => {
    const progress = run(
      routerEvent({
        intent_type: 'update_transit',
        needs_flights: false,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: false,
      })
    );

    expect(statuses(progress)).toEqual(['journey_architect:in_progress']);
    expect(progress.tasks[0].label).toBe('Trip Plan');
  });

  it('assumes the scouts run when an older backend sends no flags', () => {
    const progress = run(routerEvent({ intent_type: 'initial_planning' }));

    expect(progress.tasks).toHaveLength(4);
    expect(progress.tasks[0].status).toBe('in_progress');
    expect(progress.tasks[3].status).toBe('pending');
  });

  it('falls back to the planning path for an unknown intent', () => {
    const progress = run(routerEvent({}));

    expect(progress.phase).toBe('planning');
    expect(progress.tasks).toHaveLength(4);
  });
});

describe('run settlement', () => {
  it('marks the running step as failed when the stream errors', () => {
    const progress = run(
      routerEvent({
        intent_type: 'initial_planning',
        needs_flights: true,
        needs_hotels: false,
        needs_weather: false,
        needs_itinerary: true,
      }),
      { event: 'error', error: 'quota exceeded' }
    );

    expect(statuses(progress)).toEqual(['flight_scout:failed', 'journey_architect:pending']);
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

    applyStreamEvent(progress, nodeEvent('flight_agent'));
    applyStreamEvent(progress, nodeEvent('itinerary_agent'));

    expect(JSON.stringify(progress)).toBe(snapshot);
  });

  it('does not mutate the neutral state when routing', () => {
    const neutral = createInitialProgress();

    applyStreamEvent(neutral, routerEvent({ intent_type: 'out_of_scope' }));

    expect(neutral).toEqual({ phase: 'routing', tasks: [] });
  });
});
