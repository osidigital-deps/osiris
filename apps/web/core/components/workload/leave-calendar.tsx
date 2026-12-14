/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
// local
import type { TAwayLook } from "./away-look";
import { awayStyle } from "./away-look";
import type { THoliday, TLeave } from "./leave-utils";
import { leaveRange, monthDays, runLength } from "./leave-utils";
import { addMonths, firstOfMonth, isWorkingDay } from "./workload-utils";

type Props = {
  /** the people shown, in order */
  people: string[];
  name: (id: string) => string;
  leaves: TLeave[];
  holidays: THoliday[];
  look: TAwayLook;
  isAdmin: boolean;
  currentUserId?: string;
  onAdd: (date: string, memberId: string) => void;
  onEdit: (leave: TLeave) => void;
  onHoliday: (date: string, holiday?: THoliday) => void;
  today: string;
};

const letter = (date: string) =>
  new Date(`${date}T00:00:00Z`).toLocaleDateString(undefined, { weekday: "narrow", timeZone: "UTC" });

/** One month as a timeline: a row per person, a column per day, days in a row joined into one bar. */
export function LeaveCalendar(props: Props) {
  const { people, name, leaves, holidays, look, isAdmin, currentUserId, today } = props;
  const [month, setMonth] = useState(() => firstOfMonth(today));
  const days = monthDays(month);
  const title = new Date(`${month}T00:00:00Z`).toLocaleDateString(undefined, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
  const holidayOn = days.map((date) =>
    isWorkingDay(date) ? holidays.find((row) => row.start_date <= date && row.end_date >= date) : undefined
  );
  // the Holidays row also shows the ones that fall on a weekend, so they can be seen and changed
  const listed = days.map((date) => holidays.find((row) => row.start_date <= date && row.end_date >= date));
  const holidayKeys = listed.map((holiday) => holiday?.id ?? null);
  const shade = (date: string) => (isWorkingDay(date) ? "" : "bg-layer-3");
  const barClass = "block h-6 w-full truncate rounded-sm px-1 text-left text-caption-xs-medium";
  const emptyClass = "block h-6 w-full rounded-sm enabled:hover:bg-layer-2";
  const nameClass =
    "font-normal sticky left-0 z-10 max-w-40 truncate border-r border-b border-subtle bg-surface-1 px-2 text-left";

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
        <table className="w-full table-fixed border-separate border-spacing-0 text-caption-sm-regular">
          <colgroup>
            <col style={{ width: 160 }} />
            {days.map((date) => (
              <col key={date} style={{ width: 30 }} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <th scope="col" className={`${nameClass} top-0 z-30 py-1 text-tertiary`}>
                Person
              </th>
              {days.map((date) => (
                <th
                  key={date}
                  scope="col"
                  className={`font-normal sticky top-0 z-20 border-b border-subtle py-1 text-center ${
                    date === today ? "text-accent-primary" : "text-tertiary"
                  } ${isWorkingDay(date) ? "bg-surface-1" : "bg-layer-3"}`}
                >
                  <div className="text-caption-xs-regular">{letter(date)}</div>
                  <div className={date === today ? "font-semibold" : ""}>{Number(date.slice(8))}</div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row" className={`${nameClass} py-1 text-caption-sm-medium text-secondary`}>
                Holidays
              </th>
              {days.map((date, index) => {
                const holiday = listed[index];
                const length = runLength(holidayKeys, index);
                if (holiday && !length) return null;
                return (
                  <td key={date} colSpan={length || 1} className={`border-b border-subtle p-px ${shade(date)}`}>
                    {holiday ? (
                      <button
                        type="button"
                        title={`${holiday.name} · ${leaveRange(holiday)}`}
                        disabled={!isAdmin}
                        onClick={() => props.onHoliday(date, holiday)}
                        className={barClass}
                        style={awayStyle("holiday", look)}
                      >
                        {holiday.name}
                      </button>
                    ) : (
                      <button
                        type="button"
                        aria-label={`Add a holiday on ${date}`}
                        disabled={!isAdmin || !isWorkingDay(date)}
                        onClick={() => props.onHoliday(date)}
                        className={emptyClass}
                      />
                    )}
                  </td>
                );
              })}
            </tr>
            {people.map((memberId) => {
              const mine = leaves.filter((leave) => leave.member_id === memberId);
              const canEdit = isAdmin || memberId === currentUserId;
              const onDay = days.map((date, index) =>
                isWorkingDay(date) && !holidayOn[index]
                  ? mine.find((leave) => leave.start_date <= date && leave.end_date >= date)
                  : undefined
              );
              const keys = onDay.map((leave) => leave?.id ?? null);
              return (
                <tr key={memberId}>
                  <th scope="row" className={`${nameClass} text-body-xs-medium text-primary`}>
                    {name(memberId)}
                    {memberId === currentUserId ? " (you)" : ""}
                  </th>
                  {days.map((date, index) => {
                    const leave = onDay[index];
                    const length = runLength(keys, index);
                    if (leave && !length) return null;
                    const holiday = holidayOn[index];
                    return (
                      <td
                        key={date}
                        colSpan={length || 1}
                        className={`border-b border-subtle p-px ${shade(date)}`}
                        title={holiday ? holiday.name : undefined}
                      >
                        {leave ? (
                          <button
                            type="button"
                            title={`${name(memberId)} · ${leaveRange(leave)}${leave.note ? ` · ${leave.note}` : ""}`}
                            disabled={!canEdit}
                            onClick={() => props.onEdit(leave)}
                            className={barClass}
                            style={awayStyle("leave", look)}
                          >
                            {look === "stripes" ? "" : length > 1 ? "Leave" : "L"}
                          </button>
                        ) : holiday ? (
                          <span className="block h-6 w-full rounded-sm opacity-30" style={awayStyle("holiday", look)} />
                        ) : (
                          <button
                            type="button"
                            aria-label={`Add leave for ${name(memberId)} on ${date}`}
                            disabled={!canEdit || !isWorkingDay(date)}
                            onClick={() => props.onAdd(date, memberId)}
                            className={emptyClass}
                          />
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
