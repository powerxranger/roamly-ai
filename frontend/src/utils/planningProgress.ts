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
 * The UI must not guess which agents will run from the shape of the
 * conversation. The router classifies every message on its own, so a greeting
 * sent as a first message never reaches the research scouts, and an itinerary
 * request sent as a follow-up skips the advisor entirely. Instead, progress
 * stays neutral until the router reports its classification, and then only the
 * path that was really taken is described.
 */

type StepDefinition = Omit<PlannerTask, 'status'>;

const FLIGHT_SCOUT: StepDefinition = {
  id: 'flight_scout',
  label: 'Flights',
  sublabel: 'Searching routes, airports, and airfares',
  icon: 'flight',
  technicalRole: 'Remote Tavily MCP',
};

const HOTEL_SCOUT: StepDefinition = {
  id: 'stays_curator',
  label: 'Hotels & Stays',
  sublabel: 'Finding hotels, boutique stays, and nightly rates',
  icon: 'hotel',
  technicalRole: 'Remote Tavily MCP',
};

const WEATHER_SCOUT: StepDefinition = {
  id: 'climate_intel',
  label: 'Weather & Packing',
  sublabel: 'Checking weather forecast and packing essentials',
  icon: 'weather',
  technicalRole: 'Local Stdio FastMCP',
};

const ITINERARY_BUILD: StepDefinition = {
  id: 'journey_architect',
  label: 'Itinerary & Trip Plan',
  sublabel: 'Building day-by-day schedules, overview, and estimated budget',
  icon: 'itinerary',
  technicalRole: 'LangGraph Barrier Fan-In',
};

// After a stay or transit change the itinerary agent keeps the existing days
// and only reassembles the plan around the updated details.
const ITINERARY_REFRESH: StepDefinition = {
  id: 'journey_architect',
  label: 'Trip Plan',
  sublabel: 'Refreshing your plan with the updated details',
  icon: 'itinerary',
  technicalRole: 'LangGraph Barrier Fan-In',
};

const ITINERARY_TASK_ID = ITINERARY_BUILD.id;

/** Maps the backend node that finished a scout step to that step. */
const SCOUT_NODES: Record<string, string> = {
  flight_agent: FLIGHT_SCOUT.id,
  hotel_agent: HOTEL_SCOUT.id,
  weather_agent: WEATHER_SCOUT.id,
};

const STATUS_LINES: Record<PlanningPhase, string> = {
  routing: 'Understanding your request...',
  planning: 'Planning your trip...',
  advising: 'Looking up local recommendations...',
  guardrail: 'Writing a quick reply...',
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

/** The itinerary agent is a barrier: it starts once every scout has finished. */
function releaseItinerary(tasks: PlannerTask[]): PlannerTask[] {
  const stillScouting = tasks.some(
    (task) => task.id !== ITINERARY_TASK_ID && task.status !== 'completed'
  );
  if (stillScouting) return tasks;

  return tasks.map((task) =>
    task.id === ITINERARY_TASK_ID && task.status === 'pending'
      ? withStatus(task, 'in_progress')
      : task
  );
}

/**
 * Steps of the planning pipeline, limited to the scouts the router activated.
 * A missing flag (for example from an older backend) is read as "runs", which
 * is the default the backend agents use; a scout that is actually skipped
 * reports completion straight away.
 */
function planningTasks(event: StreamEvent): PlannerTask[] {
  const isActivated = (flag: boolean | undefined) => flag ?? true;

  const tasks: PlannerTask[] = [];
  if (isActivated(event.needs_flights)) {
    tasks.push({ ...FLIGHT_SCOUT, status: 'in_progress' });
  }
  if (isActivated(event.needs_hotels)) {
    tasks.push({ ...HOTEL_SCOUT, status: 'in_progress' });
  }
  if (isActivated(event.needs_weather)) {
    tasks.push({ ...WEATHER_SCOUT, status: 'in_progress' });
  }

  const itinerary = isActivated(event.needs_itinerary) ? ITINERARY_BUILD : ITINERARY_REFRESH;
  tasks.push({
    ...itinerary,
    status: tasks.length > 0 ? 'pending' : 'in_progress',
  });

  return tasks;
}

/** Mirrors route_supervisor on the backend: guardrail, advisor, or planning. */
function route(event: StreamEvent): PlanningProgress {
  const intentType = event.intent_type;

  if (intentType === 'out_of_scope' || intentType === 'clarification_needed') {
    return { phase: 'guardrail', tasks: [] };
  }
  if (intentType === 'general_question') {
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

/** Advances progress by one event from the backend stream. */
export function applyStreamEvent(
  progress: PlanningProgress,
  event: StreamEvent
): PlanningProgress {
  if (event.event === 'complete') return completeProgress(progress);
  if (event.event === 'error') return interruptProgress(progress);
  if (event.event !== 'node_complete') return progress;

  const node = event.node;

  // The router event is the first one, and the only one that decides the path.
  if (node === 'router_agent') return route(event);

  if (progress.phase !== 'planning') return progress;

  const scoutTaskId = node ? SCOUT_NODES[node] : undefined;
  if (scoutTaskId) {
    const tasks = progress.tasks.map((task) =>
      task.id === scoutTaskId ? withStatus(task, 'completed') : task
    );
    return { ...progress, tasks: releaseItinerary(tasks) };
  }

  if (node === 'itinerary_agent') {
    return {
      ...progress,
      tasks: progress.tasks.map((task) =>
        task.id === ITINERARY_TASK_ID ? withStatus(task, 'completed') : task
      ),
    };
  }

  return progress;
}
