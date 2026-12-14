/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { TLeave } from "./leave-utils";
import { awayCounts, awayOn, holidayNames, leaveDates, leavesBetween, monthDays, runLength } from "./leave-utils";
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

  it("counts holidays and leave in a column, a holiday winning on the same day", () => {
    const [week] = buildBuckets("week", "2026-12-14", 1);
    const cell = computeLoad([], ["a"], [week], "2026-12-14").a.cells[week.key];
    const dates = leaveDates([
      leave("1", "a", "2026-12-16", "2026-12-17"),
      leave("2", "a", "2026-12-28", "2026-12-28"),
    ]);
    // Thu 17 to Sun 20: two working days of holiday, one of them also booked as leave
    const holidays = holidayNames([{ id: "h", name: "Break", start_date: "2026-12-17", end_date: "2026-12-20" }]);
    expect(Object.keys(holidays)).toEqual(["2026-12-17", "2026-12-18"]);
    expect(awayCounts(cell, dates.a, holidays)).toEqual({ leave: 1, holiday: 2 });
    expect(awayCounts(cell, undefined, {})).toEqual({ leave: 0, holiday: 0 });
    expect(awayOn("2026-12-17", dates.a, holidays)).toEqual({ kind: "holiday", label: "Break" });
    expect(awayOn("2026-12-16", dates.a, holidays)?.kind).toBe("leave");
    expect(awayOn("2026-12-15", dates.a, holidays)).toBeNull();
  });
});

describe("leavesBetween", () => {
  it("keeps the leave that touches the range", () => {
    const all = [leave("1", "a", "2026-12-10", "2026-12-14"), leave("2", "b", "2026-12-21", "2026-12-22")];
    expect(leavesBetween(all, "2026-12-14", "2026-12-20").map((row) => row.id)).toEqual(["1"]);
  });
});

describe("runLength", () => {
  it("is the run's length at its first column and 0 elsewhere", () => {
    const keys = ["a", "a", null, "b", "a"];
    expect(keys.map((_, index) => runLength(keys, index))).toEqual([2, 0, 0, 1, 1]);
  });
});

describe("monthDays", () => {
  it("lists every day of the month", () => {
    expect(monthDays("2027-02-01")).toHaveLength(28);
    expect(monthDays("2026-12-01").at(-1)).toBe("2026-12-31");
  });
});
