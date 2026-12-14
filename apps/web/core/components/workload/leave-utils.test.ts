/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { TLeave } from "./leave-utils";
import { daysOff, leaveDates, leavesBetween, monthWeeks } from "./leave-utils";
import { buildBuckets, computeLoad } from "./workload-utils";

const leave = (id: string, member: string, start: string, end: string): TLeave => ({
  id,
  member_id: member,
  start_date: start,
  end_date: end,
  note: null,
});

describe("leaveDates", () => {
  it("lists each person's working days off, leaving weekends out", () => {
    // Fri 18 Dec to Mon 21 Dec 2026
    const dates = leaveDates([leave("1", "a", "2026-12-18", "2026-12-21")]);
    expect([...dates.a]).toEqual(["2026-12-18", "2026-12-21"]);
  });

  it("counts the days off inside a column", () => {
    const [week] = buildBuckets("week", "2026-12-14", 1);
    const cell = computeLoad([], ["a"], [week], "2026-12-14").a.cells[week.key];
    const dates = leaveDates([
      leave("1", "a", "2026-12-16", "2026-12-17"),
      leave("2", "a", "2026-12-28", "2026-12-28"),
    ]);
    expect(daysOff(cell, dates.a)).toBe(2);
    expect(daysOff(cell, undefined)).toBe(0);
  });
});

describe("leavesBetween", () => {
  it("keeps the leave that touches the range", () => {
    const all = [leave("1", "a", "2026-12-10", "2026-12-14"), leave("2", "b", "2026-12-21", "2026-12-22")];
    expect(leavesBetween(all, "2026-12-14", "2026-12-20").map((row) => row.id)).toEqual(["1"]);
  });
});

describe("monthWeeks", () => {
  it("covers the month in whole Monday-to-Sunday weeks", () => {
    const weeks = monthWeeks("2026-12-01");
    expect(weeks).toHaveLength(5);
    expect(weeks.every((week) => week.length === 7)).toBe(true);
    expect(weeks[0][0]).toBe("2026-11-30");
    expect(weeks[4][6]).toBe("2027-01-03");
  });
});
