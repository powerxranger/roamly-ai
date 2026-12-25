import {
  PlannerTask,
  PlannerTaskStatus,
  PlanningPhase,
  PlanningProgress,
  StreamEvent,
} from '../types';

/**
 * Live progress for the message the backend is processing.
 *
 * The UI must not guess which steps will run from the shape of the
 * conversation. The router classifies every message on its own, so a greeting
 * sent as the first message never reaches the research steps, and an itinerary
 * request sent as a follow-up skips the advice step entirely. Progress stays
 * neutral until the router reports its classification, then describes only the
 * path that was really taken.
 */

type StepDefinition = Omit<PlannerTask, 'status'>;

const FLIGHTS_STEP: StepDefinition = {
  id: 'flights',
  label: 'Flights',
  sublabel: 'Searching routes, airports, and airfares',
  icon: 'flight',
};

const HOTELS_STEP: StepDefinition = {
  id: 'hotels',
  label: 'Hotels & Stays',
  sublabel: 'Finding hotels, boutique stays, and nightly rates',
  icon: 'hotel',
};

const WEATHER_STEP: StepDefinition = {
  id: 'weather',
  label: 'Weather & Packing',
  sublabel: 'Checking weather forecast and packing essentials',
  icon: 'weather',
};

const ESSENTIALS_STEP: StepDefinition = {
  id: 'essentials',
  label: 'Local Essentials',
  sublabel: 'Researching phrases, etiquette, cash, connectivity, and safety',
  icon: 'essentials',
};

const ITINERARY_BUILD: StepDefinition = {
  id: 'itinerary',
  label: 'Itinerary & Trip Plan',
  sublabel: 'Building day-by-day schedules, overview, and estimated budget',
  icon: 'itinerary',
};

// After a stay or transit change the itinerary step keeps the existing days
// and only reassembles the plan around the updated details.
const ITINERARY_REFRESH: StepDefinition = {
  id: 'itinerary',
  label: 'Trip Plan',
  sublabel: 'Refreshing your plan with the updated details',
  icon: 'itinerary',
};

const ITINERARY_STEP_ID = ITINERARY_BUILD.id;
const ESSENTIALS_STEP_ID = ESSENTIALS_STEP.id;
/** Backend node that runs itinerary synthesis alongside essentials research. */
const SYNTHESIS_NODE = 'synthesize';

const STATUS_LINES: Record<PlanningPhase, string> = {
  routing: 'Understanding your request...',
  planning: 'Planning your trip...',
  advising: 'Looking up local recommendations...',
  quick_reply: 'Writing a quick reply...',
};

/** Neutral state: nothing is known about the request yet. */
export function createInitialProgress(): PlanningProgress {
  return { phase: 'routing', tasks: [] };
}

/** Only the research pipeline is shown as a card of steps. */
export function showsPipeline(phase: PlanningPhase): boolean {
  return phase === 'planning';
}

/** One-line status for the phases that are not shown as a pipeline. */
export function getStatusLine(phase: PlanningPhase): string {
  return STATUS_LINES[phase];
}

function withStatus(task: PlannerTask, status: PlannerTaskStatus): PlannerTask {
  return { ...task, status };
}

/**
 * Steps of the planning pipeline, limited to the research steps the router
 * activated. A missing flag (for example from an older backend) is read as
 * "runs", which is the default the backend steps use. Every step starts as
 * pending; the backend's node_start events mark steps in_progress.
 */
function planningTasks(event: StreamEvent): PlannerTask[] {
  const isActivated = (flag: boolean | undefined) => flag ?? true;

  const tasks: PlannerTask[] = [];
  if (isActivated(event.needs_flights)) {
    tasks.push({ ...FLIGHTS_STEP, status: 'pending' });
  }
  if (isActivated(event.needs_hotels)) {
    tasks.push({ ...HOTELS_STEP, status: 'pending' });
  }
  if (isActivated(event.needs_weather)) {
    tasks.push({ ...WEATHER_STEP, status: 'pending' });
  }
  // Essentials run with a fresh plan; itinerary and component edits keep the
  // existing block, which the backend reports as needs_essentials=false.
  if (isActivated(event.needs_essentials ?? event.needs_itinerary)) {
    tasks.push({ ...ESSENTIALS_STEP, status: 'pending' });
  }

  const itinerary = isActivated(event.needs_itinerary) ? ITINERARY_BUILD : ITINERARY_REFRESH;
  tasks.push({
    ...itinerary,
    status: 'pending',
  });

  return tasks;
}

/** Mirrors choose_path on the backend: quick reply, advice, or planning. */
function route(event: StreamEvent): PlanningProgress {
  const intentType = event.intent_type;

  if (intentType === 'off_topic' || intentType === 'needs_details') {
    return { phase: 'quick_reply', tasks: [] };
  }
  if (intentType === 'question') {
    return { phase: 'advising', tasks: [] };
  }
  return { phase: 'planning', tasks: planningTasks(event) };
}

/** The run ended, so every remaining step ended with it. */
export function completeProgress(progress: PlanningProgress): PlanningProgress {
  if (progress.tasks.every((task) => task.status === 'completed')) return progress;

  return {
    ...progress,
    tasks: progress.tasks.map((task) => withStatus(task, 'completed')),
  };
}

/** The run failed; steps that were still running are the ones interrupted. */
export function interruptProgress(progress: PlanningProgress): PlanningProgress {
  return {
    ...progress,
    tasks: progress.tasks.map((task) =>
      task.status === 'in_progress' ? withStatus(task, 'failed') : task
    ),
  };
}

/** Task ids started or completed by a backend node. */
function taskIdsForNode(node: string | undefined): string[] {
  if (!node) return [];
  if (node === SYNTHESIS_NODE) return [ITINERARY_STEP_ID, ESSENTIALS_STEP_ID];
  return [node];
}

function updateTaskStatuses(
  progress: PlanningProgress,
  node: string | undefined,
  status: PlannerTaskStatus
): PlanningProgress {
  const ids = taskIdsForNode(node);
  if (!ids.some((id) => progress.tasks.some((task) => task.id === id))) {
    return progress;
  }

  return {
    ...progress,
    tasks: progress.tasks.map((task) =>
      ids.includes(task.id) && task.status !== status ? withStatus(task, status) : task
    ),
  };
}

/** Advances progress by one event from the backend stream. */
export function applyStreamEvent(
  progress: PlanningProgress,
  event: StreamEvent
): PlanningProgress {
  if (event.event === 'complete') return completeProgress(progress);
  if (event.event === 'error') return interruptProgress(progress);
  if (event.event !== 'node_start' && event.event !== 'node_complete') return progress;

  const node = event.node;

  if (event.event === 'node_start') {
    // The router's completion event creates the planning tasks; starts before
    // that (including the router itself) have nothing to update yet.
    if (progress.phase !== 'planning') return progress;
    return updateTaskStatuses(progress, node, 'in_progress');
  }

  // The router completion event is the first one that decides the path.
  if (node === 'router') return route(event);

  if (progress.phase !== 'planning') return progress;

  return updateTaskStatuses(progress, node, 'completed');
}
