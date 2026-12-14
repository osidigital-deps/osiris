# Team leave on Workload (approved 2026-12-14)

## Intent

People record leave; Workload shows **L** on days someone is away, and a calendar shows who is off, so nobody
plans work onto an absent person.

## Approaches

- **A leave record of its own (chosen):** one row per person per date range. Does not touch work counts.
- **Leave as special work items:** no new table, but it would distort load counts and overdue colours. Rejected.

## Design

- Leave: person, first day, last day, optional note. Full days only. No approval step.
- Everyone (admin/member) adds, edits and deletes their own; workspace admins do so for anyone.
- Everyone who sees Workload sees who is off; the note goes only to that person and admins.
- One person's leave ranges may not overlap.
- Workload page: **Add leave** button. Days view shows a grey **L** on working days of leave (weekends stay blank).
  Weeks and months keep the work count and add "2L" (working days off). Overdue work still shows in cell details.
- The "leading" badge changes from "L2" to "★2".
- A **Calendar** tab on the Workload page: one month, names of who is off per day; click a day to add leave.
- The phone layout shows the same marks.

## Not in this version

Approvals, half days, public holidays, leave on timesheets.
