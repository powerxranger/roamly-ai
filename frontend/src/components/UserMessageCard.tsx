import React from 'react';
import { User } from 'lucide-react';

interface UserMessageCardProps {
  content: string;
  timestamp: Date;
}

export const UserMessageCard: React.FC<UserMessageCardProps> = ({
  content,
  timestamp,
}) => {
  const formattedTime = timestamp.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
  });

  return (
    <div className="ml-auto w-full max-w-3xl rounded-2xl border border-terracotta/20 bg-terracotta/[0.06] p-4 shadow-paper sm:p-5">
      <div className="mb-2.5 flex items-center justify-between border-b border-terracotta/15 pb-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-6 w-6 items-center justify-center rounded-full border border-terracotta/25 bg-terracotta/10 text-terracotta">
            <User className="h-3.5 w-3.5" />
          </div>
          <span className="text-xs font-semibold text-ink">You</span>
        </div>
        <span className="font-mono text-[11px] text-muted">{formattedTime}</span>
      </div>
      <p className="break-anywhere whitespace-pre-wrap text-sm leading-relaxed text-ink sm:text-base">
        {content}
      </p>
    </div>
  );
};
