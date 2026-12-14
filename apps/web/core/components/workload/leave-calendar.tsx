/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { ChevronLeft, ChevronRight, Plus } from "lucide-react";
// local
import type { TLeave } from "./leave-utils";
import { leaveRange, leavesBetween, monthWeeks } from "./leave-utils";
import { addMonths, firstOfMonth, isWorkingDay } from "./workload-utils";

type Props = {
  /** leave of the people picked in the People filter */
  leaves: TLeave[];
  name: (id: string) => string;
  canEdit: (leave: TLeave) => boolean;
  onAdd: (date: string) => void;
  onEdit: (leave: TLeave) => void;
  today: string;
};

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** One month, with the names of who is away on each working day. */
export function LeaveCalendar({ leaves, name, canEdit, onAdd, onEdit, today }: Props) {
  const [month, setMonth] = useState(() => firstOfMonth(today));
  const title = new Date(`${month}T00:00:00Z`).toLocaleDateString(undefined, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <div className="flex items-center gap-2">
        <div className="flex items-center overflow-hidden rounded-md border border-subtle">
          <button
            type="button"
            aria-label="Previous month"
            onClick={() => setMonth(addMonths(month, -1))}
            className="px-1.5 py-1 hover:bg-layer-1"
          >
            <ChevronLeft className="size-4" />
          </button>
          <button
            type="button"
            onClick={() => setMonth(firstOfMonth(today))}
            className="border-x border-subtle px-2 py-1 text-caption-md-medium hover:bg-layer-1"
          >
            Today
          </button>
          <button
            type="button"
            aria-label="Next month"
            onClick={() => setMonth(addMonths(month, 1))}
            className="px-1.5 py-1 hover:bg-layer-1"
          >
            <ChevronRight className="size-4" />
          </button>
        </div>
        <h2 className="text-body-sm-medium">{title}</h2>
      </div>
      <div className="min-h-0 flex-1 overflow-auto rounded-md border border-subtle">
        <div className="grid grid-cols-7">
          {WEEKDAYS.map((day) => (
            <div
              key={day}
              className="sticky top-0 border-b border-subtle bg-surface-1 px-1.5 py-1 text-caption-sm-medium text-tertiary"
            >
              {day}
            </div>
          ))}
          {monthWeeks(month)
            .flat()
            .map((date) => {
              const inMonth = date.slice(0, 7) === month.slice(0, 7);
              const working = isWorkingDay(date);
              const away = working ? leavesBetween(leaves, date, date) : [];
              return (
                <div
                  key={date}
                  className={`group flex min-h-20 min-w-0 flex-col gap-0.5 border-r border-b border-subtle p-1 ${
                    working ? "" : "bg-layer-3"
                  } ${inMonth ? "" : "opacity-50"}`}
                >
                  <div className="flex items-center justify-between">
                    <span
                      className={`text-caption-sm-medium ${date === today ? "rounded-sm bg-accent-primary/10 px-1 text-accent-primary" : "text-tertiary"}`}
                    >
                      {Number(date.slice(8))}
                    </span>
                    {working && (
                      <button
                        type="button"
                        aria-label={`Add leave on ${date}`}
                        onClick={() => onAdd(date)}
                        className="rounded-sm p-0.5 text-tertiary hover:bg-layer-1 focus:opacity-100 md:opacity-0 md:group-hover:opacity-100"
                      >
                        <Plus className="size-3" />
                      </button>
                    )}
                  </div>
                  {away.map((leave) => (
                    <button
                      key={leave.id}
                      type="button"
                      onClick={() => canEdit(leave) && onEdit(leave)}
                      title={`${name(leave.member_id)} · ${leaveRange(leave)}${leave.note ? ` · ${leave.note}` : ""}`}
                      className={`truncate rounded-sm bg-layer-2 px-1 text-left text-caption-xs-medium text-secondary ${
                        canEdit(leave) ? "hover:underline" : "cursor-default"
                      }`}
                    >
                      {name(leave.member_id)}
                    </button>
                  ))}
                </div>
              );
            })}
        </div>
      </div>
    </div>
  );
}
