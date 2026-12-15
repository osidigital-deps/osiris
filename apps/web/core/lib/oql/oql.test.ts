/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { TOqlContext } from "./oql";
import { applyOqlSuggestion, buildOqlMemberOptions, extractOqlOrderBy, getOqlSuggestions, validateOql } from "./oql";

const TEST_CONTEXT: TOqlContext = {
  currentUserId: "user-1",
  members: [
    { id: "user-1", label: "Alice", subtitle: "alice@example.com" },
    { id: "user-2", label: "Bob", subtitle: "bob@example.com" },
  ],
  states: [
    { id: "state-todo", label: "Todo", subtitle: "unstarted" },
    { id: "state-inprog", label: "In Progress", subtitle: "started" },
    { id: "state-todo-2", label: "Todo", subtitle: "unstarted" },
  ],
  labels: [{ id: "label-bug", label: "Bug" }],
  sprints: [{ id: "cycle-1", label: "Sprint 12" }],
  epics: [{ id: "mod-1", label: "Auth Overhaul" }],
  issueTypes: [{ id: "type-bug", label: "Bug" }],
  customProperties: [
    { name: "Severity", propertyType: "select", options: ["Sev1", "Sev2"] },
    { name: "Team Lead", propertyType: "person" },
  ],
};

describe("OQL client engine", () => {
  it("validates valid queries including functions, durations, custom fields, heldFor, and single ORDER BY", () => {
    expect(validateOql("")).toEqual({ valid: true, hasFilter: false, orderBy: null });

    const ok = validateOql(
      'assignee = currentUser() AND status IN ("In Progress", Todo) AND timeSpent >= 1.5h AND cf[Severity] = Sev1 AND heldFor = "PROJ-12" ORDER BY priority DESC',
      TEST_CONTEXT
    );
    expect(ok).toEqual({ valid: true, hasFilter: true, orderBy: "-priority" });

    expect(validateOql("actualEndDate > due").valid).toBe(true);
    expect(validateOql('created >= startOfDay("-7d")').valid).toBe(true);
    expect(validateOql("due = 2024-02-29").valid).toBe(true);
    expect(validateOql("created >= 2026-04-15T23:59:59Z").valid).toBe(true);
    expect(validateOql("sprint IN openSprints()").valid).toBe(true);
    expect(extractOqlOrderBy("ORDER BY updated DESC")).toBe("-updated_at");
  });

  it("enforces exact server validation parity on operators, functions, types, and single ORDER BY", () => {
    const unknownField = validateOql("bogus = 1");
    expect(unknownField.valid).toBe(false);
    if (!unknownField.valid) expect(unknownField.position).toBe(0);

    const unterminated = validateOql('summary ~ "abc');
    expect(unterminated.valid).toBe(false);
    if (!unterminated.valid) expect(unterminated.position).toBe(10);

    expect(validateOql("cf[Nope] = 1", TEST_CONTEXT).valid).toBe(false);
    expect(validateOql("priority = high ORDER BY summary ASC").valid).toBe(false);
    expect(validateOql("priority = high ORDER BY priority DESC, due ASC").valid).toBe(false);

    // Unsupported operators / IS EMPTY / IN
    expect(validateOql("priority ~ high").valid).toBe(false);
    expect(validateOql("stateGroup ~ started").valid).toBe(false);
    expect(validateOql("status IS EMPTY").valid).toBe(false);
    expect(validateOql("priority IS EMPTY").valid).toBe(false);
    expect(validateOql("summary = EMPTY").valid).toBe(false);
    expect(validateOql("subtask IN (true, false)").valid).toBe(false);

    // Function field compatibility & argument checks
    expect(validateOql("heldFor = currentUser()").valid).toBe(false);
    expect(validateOql("assignee = openSprints()").valid).toBe(false);
    expect(validateOql("due = currentUser()").valid).toBe(false);
    expect(validateOql("priority = today()").valid).toBe(false);
    expect(validateOql("assignee = currentUser(1)").valid).toBe(false);
    expect(validateOql('due >= today("bad")').valid).toBe(false);
    expect(validateOql("sprint ~ openSprints()").valid).toBe(false);

    // Numeric, calendar date & pre-excluded fields
    expect(validateOql('estimate > "abc"').valid).toBe(false);
    expect(validateOql('cf[Severity] > "abc"', TEST_CONTEXT).valid).toBe(false);
    expect(validateOql("due = 2026-02-30").valid).toBe(false);
    expect(validateOql("due = 2026-99-99").valid).toBe(false);
    expect(validateOql("created >= 2026-02-29T12:00:00Z").valid).toBe(false);
    expect(validateOql("stateGroup = triage").valid).toBe(false);
    expect(validateOql("archived = true").valid).toBe(false);
    expect(validateOql("draft = true").valid).toBe(false);
  });

  it("provides context-aware, deduplicated autocomplete suggestions and applies them cleanly", () => {
    const fieldSugs = getOqlSuggestions("ass", 3, TEST_CONTEXT);
    expect(fieldSugs.some((s) => s.label === "assignee")).toBe(true);

    // Priority only shows valid enum operators (no ~ or IS EMPTY)
    const priorityOps = getOqlSuggestions("priority ", 9, TEST_CONTEXT);
    expect(priorityOps.map((s) => s.label)).toEqual(["=", "!=", "IN", "NOT IN"]);

    // Order by does not suggest comma for secondary sort
    expect(getOqlSuggestions("ORDER BY updated DESC ", 22, TEST_CONTEXT)).toEqual([]);

    // Duplicate state labels across projects are deduplicated
    const statusVals = getOqlSuggestions("status = ", 9, TEST_CONTEXT);
    expect(statusVals.filter((s) => s.label === "Todo")).toHaveLength(1);

    const valSugs = getOqlSuggestions("status = In", 11, TEST_CONTEXT);
    const inProg = valSugs.find((s) => s.label === "In Progress");
    expect(inProg).toBeDefined();
    const applied = applyOqlSuggestion("status = In", inProg!);
    expect(applied.nextQuery).toBe('status = "In Progress"');

    const cfValSugs = getOqlSuggestions("cf[Severity] = ", 15, TEST_CONTEXT);
    expect(cfValSugs.map((s) => s.label)).toEqual(["Sev1", "Sev2"]);
  });

  it("excludes bot users such as Plane and respects scoped project/workspace member IDs", () => {
    const memberMap = {
      "bot-1": { id: "bot-1", display_name: "Plane", email: "bot@plane.so", is_bot: true },
      "user-1": { id: "user-1", display_name: "Alice", email: "alice@example.com", is_bot: false },
      "user-2": { id: "user-2", display_name: "Bob", email: "bob@example.com", is_bot: false },
      "user-3": { id: "user-3", first_name: "Charlie", last_name: "Ng", email: "charlie@example.com", is_bot: false },
    };

    expect(buildOqlMemberOptions(memberMap, null)).toEqual([
      { id: "user-1", label: "Alice", subtitle: "alice@example.com" },
      { id: "user-2", label: "Bob", subtitle: "bob@example.com" },
      { id: "user-3", label: "Charlie Ng", subtitle: "charlie@example.com" },
    ]);

    expect(buildOqlMemberOptions(memberMap, ["bot-1", "user-2", "user-1"])).toEqual([
      { id: "user-2", label: "Bob", subtitle: "bob@example.com" },
      { id: "user-1", label: "Alice", subtitle: "alice@example.com" },
    ]);

    expect(buildOqlMemberOptions(memberMap, []).map((m) => m.id)).toEqual(["user-1", "user-2", "user-3"]);
  });
});
