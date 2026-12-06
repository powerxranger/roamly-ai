import React from 'react';
import { CheckCircle2, Loader2 } from 'lucide-react';
import { PlannerTask } from '../types';

interface PlanningRadarProps {
  tasks: PlannerTask[];
  isProcessing: boolean;
}

export const PlanningRadar: React.FC<PlanningRadarProps> = ({
  tasks,
  isProcessing,
}) => {
  const completedCount = tasks.filter((task) => task.status === 'completed').length;
  const progressPercent = tasks.length
    ? Math.round((completedCount / tasks.length) * 100)
    : 0;

  // A refinement can activate a single step, so give each list its own width
  // instead of leaving empty columns on wide screens.
  const gridColumns = {
    1: 'lg:grid-cols-1',
    2: 'lg:grid-cols-2',
    3: 'lg:grid-cols-3',
    4: 'lg:grid-cols-4',
  }[tasks.length] ?? 'lg:grid-cols-4';

  return (
    <div
      role="status"
      aria-live="polite"
      aria-atomic="false"
      className="w-full rounded-2xl border border-line bg-cream p-5 shadow-paper sm:p-7"
    >
      <div className="mb-6 flex flex-col items-start justify-between gap-3 border-b border-line pb-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2.5">
            <span className="relative flex h-2.5 w-2.5">
              {isProcessing && (
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-marigold opacity-75" />
              )}
              <span
                className={`relative inline-flex h-2.5 w-2.5 rounded-full ${
                  isProcessing ? 'bg-terracotta' : 'bg-forest'
                }`}
              />
            </span>
            <h3 className="font-display text-lg font-semibold text-ink">
              {isProcessing ? 'On the way' : 'Plan ready'}
            </h3>
          </div>
          <p className="mt-1 text-xs text-muted">
            {isProcessing
              ? 'Understanding the request, researching the route, then shaping the days.'
              : 'Every stop on the route is complete.'}
          </p>
        </div>

        <span
          role="progressbar"
          aria-valuenow={progressPercent}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Planning progress"
          className="rounded-full border border-line bg-paper px-3 py-1 font-mono text-[11px] font-semibold text-terracotta"
        >
          {progressPercent}%
        </span>
      </div>

      {/* Rail line */}
      <div className="relative">
        {tasks.length > 1 && (
          <div className="absolute bottom-4 left-4 top-4 border-l border-dashed border-line sm:bottom-auto sm:left-4 sm:right-4 sm:top-4 sm:h-px sm:border-l-0 sm:border-t" />
        )}

        <div className={`relative grid grid-cols-1 gap-5 sm:grid-cols-2 ${gridColumns}`}>
          {tasks.map((task, index) => {
            const isActive = task.status === 'in_progress';
            const isDone = task.status === 'completed';

            return (
              <div key={task.id} className="relative flex gap-3 sm:flex-col">
                <div
                  className={`relative z-10 flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full border-2 ${
                    isDone
                      ? 'border-forest bg-forest text-cream'
                      : isActive
                      ? 'border-terracotta bg-terracotta text-cream'
                      : 'border-line bg-paper text-muted'
                  }`}
                >
                  {isDone ? (
                    <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
                  ) : isActive ? (
                    <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />
                  ) : (
                    <span aria-hidden="true" className="h-2 w-2 rounded-full bg-current" />
                  )}
                </div>

                <div className="min-w-0">
                  <div className="text-[10px] font-semibold uppercase tracking-[0.18em] text-muted">
                    Stop {index + 1}
                  </div>
                  <h4
                    className={`mt-1 text-sm font-semibold ${
                      isActive
                        ? 'text-terracotta'
                        : isDone
                        ? 'text-ink'
                        : 'text-muted'
                    }`}
                  >
                    {task.label}
                  </h4>
                  <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-muted">
                    {task.sublabel}
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
