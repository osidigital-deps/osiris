/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** Team leave: who is away on which days. Dates are ISO strings. */

import type { TCell } from "./workload-utils";
import { addDays, addMonths, isWorkingDay, mondayOf } from "./workload-utils";

export type TLeave = {
  id: string;
  member_id: string;
  start_date: string;
  /** the last day away, included */
  end_date: string;
  /** null when the viewer may not read it */
  note: string | null;
};

export type TLeaveInput = { member_id: string; start_date: string; end_date: string; note: string };

/** Each person's working days off. */
export const leaveDates = (leaves: TLeave[]): Record<string, Set<string>> => {
  const result: Record<string, Set<string>> = {};
  for (const leave of leaves) {
    const days = (result[leave.member_id] ??= new Set<string>());
    for (let day = leave.start_date; day <= leave.end_date; day = addDays(day, 1)) if (isWorkingDay(day)) days.add(day);
  }
  return result;
};

/** How many working days of a column the person is away. */
export const daysOff = (cell: TCell | undefined, dates: Set<string> | undefined): number =>
  cell && dates ? cell.days.filter((day) => dates.has(day.date)).length : 0;

/** The leave with at least one day from `start` to `end`. */
export const leavesBetween = (leaves: TLeave[], start: string, end: string): TLeave[] =>
  leaves.filter((leave) => leave.start_date <= end && leave.end_date >= start);

/** The Monday-to-Sunday weeks that hold a month; `monthStart` is its first day. */
export const monthWeeks = (monthStart: string): string[][] => {
  const last = addDays(addMonths(monthStart, 1), -1);
  const weeks: string[][] = [];
  for (let monday = mondayOf(monthStart); monday <= last; monday = addDays(monday, 7))
    weeks.push(Array.from({ length: 7 }, (_, index) => addDays(monday, index)));
  return weeks;
};

const shortDay = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" });

/** "16 Dec" or "16 Dec – 18 Dec". */
export const leaveRange = (leave: Pick<TLeave, "start_date" | "end_date">): string => {
  return leave.start_date === leave.end_date
    ? shortDay(leave.start_date)
    : `${shortDay(leave.start_date)} – ${shortDay(leave.end_date)}`;
};
