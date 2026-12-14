/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** Team leave: who is away on which days. Dates are ISO strings. */

import type { TCell } from "./workload-utils";
import { addDays, addMonths, isWorkingDay } from "./workload-utils";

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

export type THoliday = { id: string; name: string; start_date: string; end_date: string };
export type THolidayInput = Omit<THoliday, "id">;

/** The holiday on each working day that has one. */
export const holidayNames = (holidays: THoliday[]): Record<string, string> => {
  const result: Record<string, string> = {};
  for (const holiday of holidays)
    for (let day = holiday.start_date; day <= holiday.end_date; day = addDays(day, 1))
      if (isWorkingDay(day)) result[day] = holiday.name;
  return result;
};

export type TAway = { kind: "leave" | "holiday"; label: string };

/** Why a person is not working on a day; a holiday wins over their own leave. */
export const awayOn = (date: string, off: Set<string> | undefined, holidays: Record<string, string>): TAway | null => {
  if (holidays[date]) return { kind: "holiday", label: holidays[date] };
  return off?.has(date) ? { kind: "leave", label: "Leave" } : null;
};

/** How many working days of a column are holidays, and how many more the person is on leave. */
export const awayCounts = (
  cell: TCell | undefined,
  off: Set<string> | undefined,
  holidays: Record<string, string>
): { leave: number; holiday: number } => {
  const counts = { leave: 0, holiday: 0 };
  for (const day of cell?.days ?? []) {
    const away = awayOn(day.date, off, holidays);
    if (away) counts[away.kind] += 1;
  }
  return counts;
};

/** For joining days into bars: how many columns from `index` share its key, 0 when the one before already
 * does (only the first column of a run carries the label). Columns with no key give 0. */
export const runLength = (keys: (string | null)[], index: number): number => {
  const key = keys[index];
  if (!key || keys[index - 1] === key) return 0;
  let length = 1;
  while (keys[index + length] === key) length += 1;
  return length;
};

/** The leave with at least one day from `start` to `end`. */
export const leavesBetween = (leaves: TLeave[], start: string, end: string): TLeave[] =>
  leaves.filter((leave) => leave.start_date <= end && leave.end_date >= start);

/** Every day of a month; `monthStart` is its first day. */
export const monthDays = (monthStart: string): string[] => {
  const next = addMonths(monthStart, 1);
  const days: string[] = [];
  for (let day = monthStart; day < next; day = addDays(day, 1)) days.push(day);
  return days;
};

const shortDay = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" });

/** "16 Dec" or "16 Dec – 18 Dec". */
export const leaveRange = (leave: Pick<TLeave, "start_date" | "end_date">): string => {
  return leave.start_date === leave.end_date
    ? shortDay(leave.start_date)
    : `${shortDay(leave.start_date)} – ${shortDay(leave.end_date)}`;
};
