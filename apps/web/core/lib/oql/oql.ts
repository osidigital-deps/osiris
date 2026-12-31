/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// ---------------------------------------------------------------------------
// Public context & result types
// ---------------------------------------------------------------------------

export type TOqlEntityOption = {
  id: string;
  label: string;
  subtitle?: string;
};

export type TOqlCustomProperty = {
  name: string;
  propertyType: "text" | "number" | "person" | "select" | "multi_select";
  options?: string[];
};

export type TOqlContext = {
  states?: TOqlEntityOption[];
  members?: TOqlEntityOption[];
  labels?: TOqlEntityOption[];
  sprints?: TOqlEntityOption[];
  epics?: TOqlEntityOption[];
  projects?: TOqlEntityOption[];
  issueTypes?: TOqlEntityOption[];
  customProperties?: TOqlCustomProperty[];
  currentUserId?: string;
};

export type TOqlValidationResult =
  | { valid: true; hasFilter: boolean; orderBy: string | null }
  | { valid: false; error: string; position: number };

export type TOqlSuggestionKind = "field" | "operator" | "value" | "function" | "keyword";

export type TOqlSuggestion = {
  label: string;
  insertText: string;
  detail?: string;
  kind: TOqlSuggestionKind;
  replaceStart: number;
  replaceEnd: number;
};

// ---------------------------------------------------------------------------
// Field metadata
// ---------------------------------------------------------------------------

export type TOqlFieldCategory =
  | "user"
  | "status"
  | "state_group"
  | "priority"
  | "type"
  | "project"
  | "key"
  | "parent"
  | "label"
  | "sprint"
  | "epic"
  | "module"
  | "text"
  | "number"
  | "duration"
  | "date"
  | "boolean"
  | "relation"
  | "custom";

type TOqlFieldMeta = {
  canonical: string;
  displayName: string;
  category: TOqlFieldCategory;
  description: string;
  allowedOps: readonly string[];
  allowIn: boolean;
  orderByField?: string;
  supportsEmpty?: boolean;
};

const USER_OPS = ["=", "!=", "~", "!~"] as const;
const TEXT_OPS = ["~", "!~", "=", "!="] as const;
const ENUM_OPS = ["=", "!="] as const;
const COMPARE_OP_LIST = [">=", "<=", ">", "<", "=", "!="] as const;

export const OQL_PRIMARY_FIELDS: readonly TOqlFieldMeta[] = [
  {
    canonical: "assignee",
    displayName: "assignee",
    category: "user",
    description: "Work item assignees",
    allowedOps: USER_OPS,
    allowIn: true,
    orderByField: "assignees__first_name",
    supportsEmpty: true,
  },
  {
    canonical: "status",
    displayName: "status",
    category: "status",
    description: "Workflow state",
    allowedOps: USER_OPS,
    allowIn: true,
    orderByField: "state__name",
  },
  {
    canonical: "state_group",
    displayName: "stateGroup",
    category: "state_group",
    description: "State group (backlog, unstarted, started, completed, cancelled)",
    allowedOps: ENUM_OPS,
    allowIn: true,
    orderByField: "state__group",
  },
  {
    canonical: "priority",
    displayName: "priority",
    category: "priority",
    description: "Priority (urgent, high, medium, low, none)",
    allowedOps: ENUM_OPS,
    allowIn: true,
    orderByField: "priority",
  },
  {
    canonical: "type",
    displayName: "type",
    category: "type",
    description: "Work item type",
    allowedOps: USER_OPS,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "label",
    displayName: "label",
    category: "label",
    description: "Work item labels",
    allowedOps: USER_OPS,
    allowIn: true,
    orderByField: "labels__name",
    supportsEmpty: true,
  },
  {
    canonical: "sprint",
    displayName: "sprint",
    category: "sprint",
    description: "Cycle / sprint",
    allowedOps: USER_OPS,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "epic",
    displayName: "epic",
    category: "epic",
    description: "Epic / module container",
    allowedOps: USER_OPS,
    allowIn: true,
    orderByField: "issue_module__module__name",
    supportsEmpty: true,
  },
  {
    canonical: "module",
    displayName: "module",
    category: "module",
    description: "Module container",
    allowedOps: USER_OPS,
    allowIn: true,
    orderByField: "issue_module__module__name",
    supportsEmpty: true,
  },
  {
    canonical: "project",
    displayName: "project",
    category: "project",
    description: "Project identifier or name",
    allowedOps: USER_OPS,
    allowIn: true,
  },
  {
    canonical: "key",
    displayName: "key",
    category: "key",
    description: "Ticket key (e.g. PROJ-12)",
    allowedOps: USER_OPS,
    allowIn: true,
    orderByField: "sequence_id",
  },
  {
    canonical: "parent",
    displayName: "parent",
    category: "parent",
    description: "Parent work item key or title",
    allowedOps: USER_OPS,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "lead",
    displayName: "lead",
    category: "user",
    description: "Work item lead",
    allowedOps: USER_OPS,
    allowIn: true,
    orderByField: "lead__first_name",
    supportsEmpty: true,
  },
  {
    canonical: "reviewer",
    displayName: "reviewer",
    category: "user",
    description: "Work item reviewer",
    allowedOps: USER_OPS,
    allowIn: true,
    orderByField: "reviewer__first_name",
    supportsEmpty: true,
  },
  {
    canonical: "held_for",
    displayName: "heldFor",
    category: "parent",
    description: "Work item this item is held for (key or title)",
    allowedOps: USER_OPS,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "reporter",
    displayName: "reporter",
    category: "user",
    description: "Creator / reporter",
    allowedOps: USER_OPS,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "watcher",
    displayName: "watcher",
    category: "user",
    description: "Subscribers / watchers",
    allowedOps: USER_OPS,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "mention",
    displayName: "mention",
    category: "user",
    description: "Mentioned users",
    allowedOps: USER_OPS,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "summary",
    displayName: "summary",
    category: "text",
    description: "Title / summary",
    allowedOps: TEXT_OPS,
    allowIn: true,
  },
  {
    canonical: "description",
    displayName: "description",
    category: "text",
    description: "Description text",
    allowedOps: TEXT_OPS,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "comment",
    displayName: "comment",
    category: "text",
    description: "Comment text",
    allowedOps: TEXT_OPS,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "text",
    displayName: "text",
    category: "text",
    description: "Full-text search (title, description, comments, key)",
    allowedOps: TEXT_OPS,
    allowIn: true,
  },
  {
    canonical: "estimate",
    displayName: "estimate",
    category: "number",
    description: "Estimate / story points",
    allowedOps: COMPARE_OP_LIST,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "time_spent",
    displayName: "timeSpent",
    category: "duration",
    description: "Logged work time (e.g. 8h, 30m, 2d)",
    allowedOps: COMPARE_OP_LIST,
    allowIn: true,
    supportsEmpty: true,
  },
  {
    canonical: "due",
    displayName: "due",
    category: "date",
    description: "Due / target date",
    allowedOps: COMPARE_OP_LIST,
    allowIn: true,
    orderByField: "target_date",
    supportsEmpty: true,
  },
  {
    canonical: "start_date",
    displayName: "startDate",
    category: "date",
    description: "Start date",
    allowedOps: COMPARE_OP_LIST,
    allowIn: true,
    orderByField: "start_date",
    supportsEmpty: true,
  },
  {
    canonical: "created",
    displayName: "created",
    category: "date",
    description: "Created timestamp",
    allowedOps: COMPARE_OP_LIST,
    allowIn: true,
    orderByField: "created_at",
  },
  {
    canonical: "updated",
    displayName: "updated",
    category: "date",
    description: "Updated timestamp",
    allowedOps: COMPARE_OP_LIST,
    allowIn: true,
    orderByField: "updated_at",
  },
  {
    canonical: "completed",
    displayName: "completed",
    category: "date",
    description: "Completed timestamp",
    allowedOps: COMPARE_OP_LIST,
    allowIn: true,
    orderByField: "completed_at",
    supportsEmpty: true,
  },
  {
    canonical: "actual_end_date",
    displayName: "actualEndDate",
    category: "date",
    description: "Actual end date",
    allowedOps: COMPARE_OP_LIST,
    allowIn: true,
    orderByField: "actual_end_date",
    supportsEmpty: true,
  },
  {
    canonical: "review_date",
    displayName: "reviewDate",
    category: "date",
    description: "Review date",
    allowedOps: COMPARE_OP_LIST,
    allowIn: true,
    orderByField: "review_date",
    supportsEmpty: true,
  },
  {
    canonical: "has_subtasks",
    displayName: "hasSubtasks",
    category: "boolean",
    description: "Has child sub-items",
    allowedOps: ENUM_OPS,
    allowIn: false,
  },
  {
    canonical: "subtask",
    displayName: "subtask",
    category: "boolean",
    description: "Is a sub-item",
    allowedOps: ENUM_OPS,
    allowIn: false,
  },
  {
    canonical: "has_work_logs",
    displayName: "hasWorkLogs",
    category: "boolean",
    description: "Has logged work time",
    allowedOps: ENUM_OPS,
    allowIn: false,
  },
  {
    canonical: "has_links",
    displayName: "hasLinks",
    category: "boolean",
    description: "Has external links",
    allowedOps: ENUM_OPS,
    allowIn: false,
  },
  {
    canonical: "has_attachments",
    displayName: "hasAttachments",
    category: "boolean",
    description: "Has attachments",
    allowedOps: ENUM_OPS,
    allowIn: false,
  },
  {
    canonical: "is_blocked",
    displayName: "isBlocked",
    category: "boolean",
    description: "Blocked by another item",
    allowedOps: ENUM_OPS,
    allowIn: false,
  },
  {
    canonical: "blocked_by",
    displayName: "blockedBy",
    category: "relation",
    description: "Blocking work item key or title",
    allowedOps: USER_OPS,
    allowIn: true,
  },
] as const;

const META_BY_CANONICAL = new Map<string, TOqlFieldMeta>(OQL_PRIMARY_FIELDS.map((item) => [item.canonical, item]));

const ALIAS_TO_CANONICAL: Record<string, string> = {
  project: "project",
  key: "key",
  type: "type",
  issuetype: "type",
  issue_type: "type",
  status: "status",
  state: "status",
  stategroup: "state_group",
  state_group: "state_group",
  statuscategory: "state_group",
  status_category: "state_group",
  priority: "priority",
  assignee: "assignee",
  assignees: "assignee",
  reporter: "reporter",
  creator: "reporter",
  createdby: "reporter",
  created_by: "reporter",
  lead: "lead",
  reviewer: "reviewer",
  heldfor: "held_for",
  held_for: "held_for",
  heldby: "held_for",
  held_by: "held_for",
  watcher: "watcher",
  watchers: "watcher",
  subscriber: "watcher",
  subscribers: "watcher",
  mention: "mention",
  mentions: "mention",
  label: "label",
  labels: "label",
  sprint: "sprint",
  cycle: "sprint",
  epic: "epic",
  module: "module",
  parent: "parent",
  summary: "summary",
  title: "summary",
  name: "summary",
  description: "description",
  comment: "comment",
  comments: "comment",
  text: "text",
  estimate: "estimate",
  storypoints: "estimate",
  story_points: "estimate",
  points: "estimate",
  point: "estimate",
  timespent: "time_spent",
  time_spent: "time_spent",
  loggedtime: "time_spent",
  logged_time: "time_spent",
  created: "created",
  createdat: "created",
  created_at: "created",
  updated: "updated",
  updatedat: "updated",
  updated_at: "updated",
  startdate: "start_date",
  start_date: "start_date",
  due: "due",
  duedate: "due",
  due_date: "due",
  targetdate: "due",
  target_date: "due",
  completed: "completed",
  completedat: "completed",
  completed_at: "completed",
  resolved: "completed",
  resolutiondate: "completed",
  actualenddate: "actual_end_date",
  actual_end_date: "actual_end_date",
  reviewdate: "review_date",
  review_date: "review_date",
  hassubtasks: "has_subtasks",
  has_subtasks: "has_subtasks",
  subtask: "subtask",
  issubtask: "subtask",
  hasworklogs: "has_work_logs",
  has_work_logs: "has_work_logs",
  haslinks: "has_links",
  has_links: "has_links",
  hasattachments: "has_attachments",
  has_attachments: "has_attachments",
  blockedby: "blocked_by",
  blocked_by: "blocked_by",
  isblocked: "is_blocked",
  is_blocked: "is_blocked",
};

const DATE_CANONICAL_FIELDS = new Set([
  "created",
  "updated",
  "start_date",
  "due",
  "completed",
  "actual_end_date",
  "review_date",
]);
const DATE_FUNCTIONS = new Set([
  "today",
  "now",
  "startofday",
  "endofday",
  "startofweek",
  "endofweek",
  "startofmonth",
  "endofmonth",
  "startofyear",
  "endofyear",
]);
const SPRINT_FUNCTIONS = new Set(["opensprints", "futuresprints", "closedsprints"]);
const COMPARE_OPS = new Set(["=", "!=", ">", ">=", "<", "<="]);

const REL_OFFSET_RE = /^[+-]?\d+\s*[dwmyDWMY]$/;
const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const ISO_DATETIME_RE = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$/;
const DURATION_PART_RE = /(\d+(?:\.\d+)?)\s*([wdhmWDHM])/g;

function isValidCalendarDate(year: number, month: number, day: number): boolean {
  if (month < 1 || month > 12 || day < 1 || day > 31) return false;
  const d = new Date(Date.UTC(year, month - 1, day));
  return d.getUTCFullYear() === year && d.getUTCMonth() === month - 1 && d.getUTCDate() === day;
}

function isValidIsoDateOrDatetime(raw: string): boolean {
  const dateMatch = ISO_DATE_RE.exec(raw);
  if (dateMatch) {
    return isValidCalendarDate(Number(dateMatch[1]), Number(dateMatch[2]), Number(dateMatch[3]));
  }
  const dtMatch = ISO_DATETIME_RE.exec(raw);
  if (dtMatch) {
    const validDate = isValidCalendarDate(Number(dtMatch[1]), Number(dtMatch[2]), Number(dtMatch[3]));
    if (!validDate) return false;
    const hour = Number(dtMatch[4]);
    const minute = Number(dtMatch[5]);
    const second = dtMatch[6] ? Number(dtMatch[6]) : 0;
    return hour <= 23 && minute <= 59 && second <= 59;
  }
  return false;
}

// ---------------------------------------------------------------------------
// Lexer & AST
// ---------------------------------------------------------------------------

export class ClientOqlError extends Error {
  position: number;
  constructor(message: string, position: number) {
    super(message);
    this.position = position;
  }
}

type TokenKind = "IDENT" | "STRING" | "CF_FIELD" | "OP" | "LPAREN" | "RPAREN" | "COMMA" | "KEYWORD" | "EOF";

type Token = {
  kind: TokenKind;
  value: string;
  position: number;
  end: number;
};

const KEYWORDS = new Set(["AND", "OR", "NOT", "IN", "IS", "EMPTY", "NULL", "ORDER", "BY", "ASC", "DESC"]);

function tokenizeOql(text: string): Token[] {
  const tokens: Token[] = [];
  const n = text.length;
  let i = 0;

  while (i < n) {
    const ch = text[i]!;
    if (/\s/.test(ch)) {
      i += 1;
      continue;
    }

    if (ch === "(") {
      tokens.push({ kind: "LPAREN", value: "(", position: i, end: i + 1 });
      i += 1;
      continue;
    }
    if (ch === ")") {
      tokens.push({ kind: "RPAREN", value: ")", position: i, end: i + 1 });
      i += 1;
      continue;
    }
    if (ch === ",") {
      tokens.push({ kind: "COMMA", value: ",", position: i, end: i + 1 });
      i += 1;
      continue;
    }

    const two = text.slice(i, i + 2);
    if (two === "!=" || two === ">=" || two === "<=" || two === "!~") {
      tokens.push({ kind: "OP", value: two, position: i, end: i + 2 });
      i += 2;
      continue;
    }

    if (ch === "=" || ch === ">" || ch === "<" || ch === "~") {
      tokens.push({ kind: "OP", value: ch, position: i, end: i + 1 });
      i += 1;
      continue;
    }

    if (ch === '"' || ch === "'") {
      const quote = ch;
      const start = i;
      i += 1;
      let buf = "";
      let closed = false;
      while (i < n) {
        const c = text[i]!;
        if (c === "\\" && i + 1 < n) {
          buf += text[i + 1];
          i += 2;
          continue;
        }
        if (c === quote) {
          closed = true;
          i += 1;
          break;
        }
        buf += c;
        i += 1;
      }
      if (!closed) {
        throw new ClientOqlError("Unterminated string literal", start);
      }
      tokens.push({ kind: "STRING", value: buf, position: start, end: i });
      continue;
    }

    if (text.slice(i, i + 3).toLowerCase() === "cf[") {
      const start = i;
      i += 3;
      while (i < n && /\s/.test(text[i]!)) i += 1;
      let propName = "";
      if (i < n && (text[i] === '"' || text[i] === "'")) {
        const q = text[i]!;
        i += 1;
        let closed = false;
        while (i < n) {
          if (text[i] === "\\" && i + 1 < n) {
            propName += text[i + 1];
            i += 2;
            continue;
          }
          if (text[i] === q) {
            closed = true;
            i += 1;
            break;
          }
          propName += text[i];
          i += 1;
        }
        if (!closed) {
          throw new ClientOqlError("Unterminated custom property name", start);
        }
        while (i < n && /\s/.test(text[i]!)) i += 1;
        if (i >= n || text[i] !== "]") {
          throw new ClientOqlError("Expected ']' closing custom property reference", i);
        }
        i += 1;
      } else {
        const nameStart = i;
        while (i < n && text[i] !== "]") i += 1;
        if (i >= n || text[i] !== "]") {
          throw new ClientOqlError("Expected ']' closing custom property reference", start);
        }
        propName = text.slice(nameStart, i).trim();
        i += 1;
      }
      propName = propName.trim();
      if (!propName) {
        throw new ClientOqlError("Custom property name inside cf[...] cannot be empty", start);
      }
      tokens.push({ kind: "CF_FIELD", value: propName, position: start, end: i });
      continue;
    }

    if (ch === "!") {
      throw new ClientOqlError("Unexpected '!' (use '!=', '!~', or 'NOT')", i);
    }

    if (ch !== "[" && ch !== "]" && ch !== "{" && ch !== "}") {
      const start = i;
      while (i < n) {
        const c = text[i]!;
        if (/\s/.test(c) || "(),=!<>~[]\"'".includes(c)) break;
        i += 1;
      }
      const word = text.slice(start, i);
      const upper = word.toUpperCase();
      if (KEYWORDS.has(upper)) {
        tokens.push({ kind: "KEYWORD", value: upper, position: start, end: i });
      } else {
        tokens.push({ kind: "IDENT", value: word, position: start, end: i });
      }
      continue;
    }

    throw new ClientOqlError(`Unexpected character '${ch}'`, i);
  }

  tokens.push({ kind: "EOF", value: "", position: n, end: n });
  return tokens;
}

type ValueNode =
  | { kind: "literal"; value: string; quoted: boolean; position: number }
  | { kind: "function"; name: string; args: { value: string; quoted: boolean; position: number }[]; position: number };

type FieldRef = { name: string; isCustom: boolean; position: number };

type ExprNode =
  | { kind: "comparison"; field: FieldRef; operator: string; value: ValueNode; position: number }
  | { kind: "in"; field: FieldRef; values: ValueNode[]; negated: boolean; position: number }
  | { kind: "is_empty"; field: FieldRef; negated: boolean; position: number }
  | { kind: "logic"; op: "AND" | "OR"; left: ExprNode; right: ExprNode }
  | { kind: "not"; child: ExprNode };

type OrderByItem = { field: FieldRef; direction: "ASC" | "DESC"; position: number };
type ParsedAst = { expr: ExprNode | null; orderBy: OrderByItem[] };

class OqlParser {
  private pos = 0;
  constructor(private readonly tokens: Token[]) {}

  private peek(offset = 0): Token {
    const idx = this.pos + offset;
    return this.tokens[idx] ?? this.tokens[this.tokens.length - 1]!;
  }

  private advance(): Token {
    const tok = this.peek();
    if (this.pos < this.tokens.length - 1) this.pos += 1;
    return tok;
  }

  private matchKeyword(kw: string): boolean {
    const tok = this.peek();
    if (tok.kind === "KEYWORD" && tok.value === kw) {
      this.advance();
      return true;
    }
    return false;
  }

  parse(): ParsedAst {
    if (this.peek().kind === "EOF") return { expr: null, orderBy: [] };
    let expr: ExprNode | null = null;
    if (!(this.peek().kind === "KEYWORD" && this.peek().value === "ORDER")) {
      expr = this.parseOr(0);
    }
    const orderBy: OrderByItem[] = [];
    if (this.matchKeyword("ORDER")) {
      if (!this.matchKeyword("BY")) {
        throw new ClientOqlError("Expected 'BY' after 'ORDER'", this.peek().position);
      }
      const field = this.parseFieldRef();
      let direction: "ASC" | "DESC" = "ASC";
      const next = this.peek();
      if (next.kind === "KEYWORD" && (next.value === "ASC" || next.value === "DESC")) {
        direction = next.value;
        this.advance();
      }
      if (this.peek().kind === "COMMA") {
        throw new ClientOqlError(
          "Multiple ORDER BY fields are not supported; sort by a single field",
          this.peek().position
        );
      }
      orderBy.push({ field, direction, position: field.position });
    }
    if (this.peek().kind !== "EOF") {
      const tok = this.peek();
      throw new ClientOqlError(`Unexpected token '${tok.value}'`, tok.position);
    }
    return { expr, orderBy };
  }

  private parseOr(depth: number): ExprNode {
    if (depth > 20) throw new ClientOqlError("Query nesting exceeds maximum allowed depth", this.peek().position);
    let left = this.parseAnd(depth);
    while (this.matchKeyword("OR")) {
      const right = this.parseAnd(depth);
      left = { kind: "logic", op: "OR", left, right };
    }
    return left;
  }

  private parseAnd(depth: number): ExprNode {
    let left = this.parseNot(depth);
    while (this.matchKeyword("AND")) {
      const right = this.parseNot(depth);
      left = { kind: "logic", op: "AND", left, right };
    }
    return left;
  }

  private parseNot(depth: number): ExprNode {
    if (this.matchKeyword("NOT")) return { kind: "not", child: this.parseNot(depth + 1) };
    if (this.peek().kind === "LPAREN") {
      const lp = this.advance();
      if (this.peek().kind === "RPAREN") {
        throw new ClientOqlError("Empty parentheses '()' are not valid", lp.position);
      }
      const inner = this.parseOr(depth + 1);
      if (this.peek().kind !== "RPAREN") {
        throw new ClientOqlError("Expected ')' to close parenthesized expression", this.peek().position);
      }
      this.advance();
      return inner;
    }
    return this.parsePredicate();
  }

  private parseFieldRef(): FieldRef {
    const tok = this.peek();
    if (tok.kind === "CF_FIELD") {
      this.advance();
      return { name: tok.value, isCustom: true, position: tok.position };
    }
    if (tok.kind === "IDENT" || tok.kind === "STRING") {
      this.advance();
      return { name: tok.value, isCustom: false, position: tok.position };
    }
    if (tok.kind === "EOF") throw new ClientOqlError("Expected a field name", tok.position);
    throw new ClientOqlError(`Expected a field name, got '${tok.value}'`, tok.position);
  }

  private parsePredicate(): ExprNode {
    const field = this.parseFieldRef();
    const tok = this.peek();

    if (tok.kind === "KEYWORD" && tok.value === "IS") {
      this.advance();
      const negated = this.matchKeyword("NOT");
      const target = this.peek();
      if (target.kind === "KEYWORD" && (target.value === "EMPTY" || target.value === "NULL")) {
        this.advance();
        return { kind: "is_empty", field, negated, position: tok.position };
      }
      throw new ClientOqlError("Expected EMPTY or NULL after IS", target.position);
    }

    if (
      tok.kind === "KEYWORD" &&
      tok.value === "NOT" &&
      this.peek(1).kind === "KEYWORD" &&
      this.peek(1).value === "IN"
    ) {
      this.advance();
      this.advance();
      const values = this.parseInValues(tok.position);
      return { kind: "in", field, values, negated: true, position: tok.position };
    }

    if (tok.kind === "KEYWORD" && tok.value === "IN") {
      this.advance();
      const values = this.parseInValues(tok.position);
      return { kind: "in", field, values, negated: false, position: tok.position };
    }

    if (tok.kind === "OP") {
      const opTok = this.advance();
      const value = this.parseValue();
      return { kind: "comparison", field, operator: opTok.value, value, position: opTok.position };
    }

    throw new ClientOqlError(
      `Expected operator (=, !=, ~, !~, >, >=, <, <=, IN, IS EMPTY) after field '${field.name}'`,
      tok.position
    );
  }

  private parseInValues(opPos: number): ValueNode[] {
    if (this.peek().kind !== "LPAREN") {
      const single = this.parseValue();
      if (single.kind === "function") return [single];
      throw new ClientOqlError("Expected '(' after IN", this.peek().position);
    }
    this.advance();
    if (this.peek().kind === "RPAREN") throw new ClientOqlError("IN (...) list cannot be empty", opPos);
    const values: ValueNode[] = [this.parseValue()];
    while (this.peek().kind === "COMMA") {
      this.advance();
      values.push(this.parseValue());
    }
    if (this.peek().kind !== "RPAREN") {
      throw new ClientOqlError("Expected ')' or ',' in IN (...) list", this.peek().position);
    }
    this.advance();
    return values;
  }

  private parseValue(): ValueNode {
    const tok = this.peek();
    if (tok.kind === "STRING") {
      this.advance();
      return { kind: "literal", value: tok.value, quoted: true, position: tok.position };
    }
    if (tok.kind === "IDENT") {
      if (this.peek(1).kind === "LPAREN") {
        const fnTok = this.advance();
        this.advance();
        const args: { value: string; quoted: boolean; position: number }[] = [];
        if (this.peek().kind !== "RPAREN") {
          while (true) {
            const argTok = this.peek();
            if (argTok.kind === "STRING" || argTok.kind === "IDENT") {
              this.advance();
              args.push({ value: argTok.value, quoted: argTok.kind === "STRING", position: argTok.position });
            } else {
              throw new ClientOqlError(`Invalid argument in ${fnTok.value}(...)`, argTok.position);
            }
            if (this.peek().kind === "COMMA") {
              this.advance();
              continue;
            }
            break;
          }
        }
        if (this.peek().kind !== "RPAREN") {
          throw new ClientOqlError(`Expected ')' closing ${fnTok.value}(...)`, this.peek().position);
        }
        this.advance();
        return { kind: "function", name: fnTok.value, args, position: fnTok.position };
      }
      this.advance();
      return { kind: "literal", value: tok.value, quoted: false, position: tok.position };
    }
    if (tok.kind === "KEYWORD" && (tok.value === "EMPTY" || tok.value === "NULL")) {
      this.advance();
      return { kind: "literal", value: "EMPTY", quoted: false, position: tok.position };
    }
    throw new ClientOqlError("Expected a value", tok.position);
  }
}

function validateAstNode(node: ExprNode, context?: TOqlContext): void {
  if (node.kind === "logic") {
    validateAstNode(node.left, context);
    validateAstNode(node.right, context);
    return;
  }
  if (node.kind === "not") {
    validateAstNode(node.child, context);
    return;
  }

  const validateField = (field: FieldRef): string | null => {
    if (field.isCustom) {
      if (context?.customProperties?.length) {
        const found = context.customProperties.some((p) => p.name.toLowerCase() === field.name.toLowerCase());
        if (!found) throw new ClientOqlError(`Unknown custom property '${field.name}'`, field.position);
      }
      return null;
    }
    const canonical = ALIAS_TO_CANONICAL[field.name.trim().toLowerCase()];
    if (!canonical) throw new ClientOqlError(`Unknown field '${field.name}'`, field.position);
    return canonical;
  };

  const canonical = validateField(node.field);
  const meta = canonical ? META_BY_CANONICAL.get(canonical) : undefined;
  const customProp = node.field.isCustom
    ? context?.customProperties?.find((p) => p.name.toLowerCase() === node.field.name.toLowerCase())
    : undefined;

  const validateValueNode = (val: ValueNode, op: string) => {
    if (val.kind === "function") {
      const fn = val.name.toLowerCase();
      if (fn === "currentuser") {
        const isPersonCustom = node.field.isCustom && (!customProp || customProp.propertyType === "person");
        if (meta?.category !== "user" && !isPersonCustom) {
          throw new ClientOqlError(
            `Function '${val.name}()' cannot be used with field '${node.field.name}'`,
            val.position
          );
        }
        if (op !== "=" && op !== "!=") {
          throw new ClientOqlError(`Operator '${op}' cannot be used with ${val.name}()`, val.position);
        }
        if (val.args.length > 0) {
          throw new ClientOqlError("currentUser() does not take any arguments", val.position);
        }
        return;
      }
      if (SPRINT_FUNCTIONS.has(fn)) {
        if (canonical !== "sprint") {
          throw new ClientOqlError(
            `Function '${val.name}()' cannot be used with field '${node.field.name}'`,
            val.position
          );
        }
        if (op !== "=" && op !== "!=") {
          throw new ClientOqlError(`Operator '${op}' cannot be used with ${val.name}()`, val.position);
        }
        if (val.args.length > 0) {
          throw new ClientOqlError(`${val.name}() does not take any arguments`, val.position);
        }
        return;
      }
      if (DATE_FUNCTIONS.has(fn)) {
        if (!canonical || !DATE_CANONICAL_FIELDS.has(canonical)) {
          throw new ClientOqlError(
            `Function '${val.name}()' cannot be used with field '${node.field.name}'`,
            val.position
          );
        }
        if (val.args.length > 1) {
          throw new ClientOqlError(`Function ${val.name}() accepts at most 1 offset argument`, val.position);
        }
        if (val.args.length === 1) {
          const offsetRaw = val.args[0]!.value.trim();
          if (!REL_OFFSET_RE.test(offsetRaw)) {
            throw new ClientOqlError(
              `Invalid relative date offset '${offsetRaw}' (examples: -7d, +3d, -2w, +1m)`,
              val.args[0]!.position
            );
          }
        }
        return;
      }
      throw new ClientOqlError(`Unsupported function '${val.name}()'`, val.position);
    }

    if (node.field.isCustom) {
      if (op === ">" || op === ">=" || op === "<" || op === "<=") {
        const raw = val.value.trim();
        if (!/^-?\d+(?:\.\d+)?$/.test(raw)) {
          throw new ClientOqlError(`Expected numeric value for cf[${node.field.name}] ${op} comparison`, val.position);
        }
      }
      return;
    }

    if (canonical === "state_group") {
      if (val.value.trim().toLowerCase() === "triage") {
        throw new ClientOqlError(
          "State group 'triage' is managed in Intake and cannot be queried in OQL",
          val.position
        );
      }
    }

    if (canonical === "estimate") {
      if (op === ">" || op === ">=" || op === "<" || op === "<=") {
        const raw = val.value.trim();
        if (!/^-?\d+$/.test(raw)) {
          throw new ClientOqlError(`Expected integer for estimate ${op} comparison, got '${raw}'`, val.position);
        }
      }
      return;
    }

    if (canonical && DATE_CANONICAL_FIELDS.has(canonical)) {
      if (!COMPARE_OPS.has(op)) {
        throw new ClientOqlError(`Operator '${op}' is not valid for date field '${node.field.name}'`, node.position);
      }
      const raw = val.value.trim();
      const rhsField = !val.quoted ? ALIAS_TO_CANONICAL[raw.toLowerCase()] : undefined;
      if (rhsField && DATE_CANONICAL_FIELDS.has(rhsField)) return;
      if (REL_OFFSET_RE.test(raw) || isValidIsoDateOrDatetime(raw)) return;
      throw new ClientOqlError(
        `Invalid date value '${raw}' (use YYYY-MM-DD, -7d/+3d, today(), startOfWeek(), etc.)`,
        val.position
      );
    }

    if (canonical === "time_spent") {
      if (!COMPARE_OPS.has(op)) {
        throw new ClientOqlError(`Operator '${op}' is not valid for timeSpent`, node.position);
      }
      const raw = val.value.trim();
      if (/^\d+(?:\.\d+)?$/.test(raw)) return;
      DURATION_PART_RE.lastIndex = 0;
      const hasParts = DURATION_PART_RE.test(raw);
      DURATION_PART_RE.lastIndex = 0;
      const remainder = raw.replace(DURATION_PART_RE, "").trim();
      if (!hasParts || remainder.length > 0) {
        throw new ClientOqlError(`Invalid duration '${raw}' (examples: 30m, 1.5h, 8h, 2d)`, val.position);
      }
      return;
    }

    if (meta?.category === "boolean") {
      const low = val.value.trim().toLowerCase();
      if (!["true", "false", "yes", "no", "1", "0"].includes(low)) {
        throw new ClientOqlError(`Invalid boolean value '${val.value}'`, val.position);
      }
    }
  };

  if (node.kind === "is_empty") {
    if (!node.field.isCustom && !meta?.supportsEmpty) {
      throw new ClientOqlError(`IS EMPTY is not supported for field '${node.field.name}'`, node.position);
    }
    return;
  }

  if (node.kind === "in") {
    if (!node.field.isCustom && !meta?.allowIn) {
      throw new ClientOqlError(`IN is not valid for field '${node.field.name}'`, node.position);
    }
    for (const v of node.values) validateValueNode(v, "=");
    return;
  }

  // Handle `field = EMPTY` / `field != EMPTY`
  if (
    node.value.kind === "literal" &&
    !node.value.quoted &&
    node.value.value.toUpperCase() === "EMPTY" &&
    (node.operator === "=" || node.operator === "!=")
  ) {
    if (!node.field.isCustom && !meta?.supportsEmpty) {
      throw new ClientOqlError(`IS EMPTY is not supported for field '${node.field.name}'`, node.position);
    }
    return;
  }

  if (meta && !meta.allowedOps.includes(node.operator)) {
    throw new ClientOqlError(`Operator '${node.operator}' is not valid for field '${node.field.name}'`, node.position);
  }

  validateValueNode(node.value, node.operator);
}

function resolveOrderBy(orderBy: OrderByItem[]): string | null {
  if (orderBy.length === 0) return null;
  const first = orderBy[0]!;
  if (first.field.isCustom) {
    throw new ClientOqlError(`ORDER BY is not supported on custom property cf[${first.field.name}]`, first.position);
  }
  for (const item of orderBy) {
    if (item.field.isCustom) {
      throw new ClientOqlError(`ORDER BY is not supported on custom property cf[${item.field.name}]`, item.position);
    }
    const canonical = ALIAS_TO_CANONICAL[item.field.name.trim().toLowerCase()];
    if (!canonical) throw new ClientOqlError(`Unknown field '${item.field.name}'`, item.position);
    const meta = META_BY_CANONICAL.get(canonical);
    if (!meta?.orderByField) {
      throw new ClientOqlError(`Field '${item.field.name}' cannot be used in ORDER BY`, item.position);
    }
  }
  const canonicalFirst = ALIAS_TO_CANONICAL[first.field.name.trim().toLowerCase()]!;
  const mapped = META_BY_CANONICAL.get(canonicalFirst)!.orderByField!;
  return first.direction === "DESC" ? `-${mapped}` : mapped;
}

// ---------------------------------------------------------------------------
// Public validation & ORDER BY extraction
// ---------------------------------------------------------------------------

export function validateOql(query: string, context?: TOqlContext): TOqlValidationResult {
  if (!query.trim()) {
    return { valid: true, hasFilter: false, orderBy: null };
  }
  try {
    const tokens = tokenizeOql(query);
    const ast = new OqlParser(tokens).parse();
    if (ast.expr) validateAstNode(ast.expr, context);
    const orderBy = resolveOrderBy(ast.orderBy);
    return { valid: true, hasFilter: ast.expr !== null, orderBy };
  } catch (err) {
    if (err instanceof ClientOqlError) {
      return { valid: false, error: err.message, position: err.position };
    }
    return { valid: false, error: "Invalid OQL query", position: 0 };
  }
}

export function extractOqlOrderBy(query: string): string | null {
  const res = validateOql(query);
  return res.valid ? res.orderBy : null;
}

// ---------------------------------------------------------------------------
// Context-aware autocomplete
// ---------------------------------------------------------------------------

function quoteIfNeeded(raw: string): string {
  if (/[^A-Za-z0-9_.\-+]/.test(raw) || KEYWORDS.has(raw.toUpperCase()) || raw === "") {
    return `"${raw.replaceAll("\\", "\\\\").replaceAll('"', '\\"')}"`;
  }
  return raw;
}

function getFragmentBeforeCursor(query: string, cursor: number): { prefix: string; replaceStart: number } {
  const clamped = Math.max(0, Math.min(cursor, query.length));
  let start = clamped;
  while (start > 0) {
    const ch = query[start - 1]!;
    if (/\s/.test(ch) || "(),=!<>~".includes(ch)) break;
    start -= 1;
  }
  return {
    prefix: query.slice(start, clamped),
    replaceStart: start,
  };
}

function fieldSuggestions(
  context?: TOqlContext,
  orderByOnly = false
): Omit<TOqlSuggestion, "replaceStart" | "replaceEnd">[] {
  const out: Omit<TOqlSuggestion, "replaceStart" | "replaceEnd">[] = [];
  for (const field of OQL_PRIMARY_FIELDS) {
    if (orderByOnly && !field.orderByField) continue;
    out.push({
      label: field.displayName,
      insertText: `${field.displayName} `,
      detail: field.description,
      kind: "field",
    });
  }
  if (!orderByOnly && context?.customProperties) {
    for (const prop of context.customProperties) {
      const ref = /[^A-Za-z0-9_-]/.test(prop.name) ? `cf["${prop.name}"]` : `cf[${prop.name}]`;
      out.push({
        label: ref,
        insertText: `${ref} `,
        detail: `Custom (${prop.propertyType})`,
        kind: "field",
      });
    }
  }
  return out;
}

const OPERATOR_DETAIL: Record<string, string> = {
  "=": "Equals",
  "!=": "Not equal",
  "~": "Contains",
  "!~": "Does not contain",
  ">=": "On or after / at least",
  "<=": "On or before / at most",
  ">": "After / greater than",
  "<": "Before / less than",
};

function operatorSuggestionsForMeta(meta: TOqlFieldMeta): Omit<TOqlSuggestion, "replaceStart" | "replaceEnd">[] {
  const out: Omit<TOqlSuggestion, "replaceStart" | "replaceEnd">[] = meta.allowedOps.map((op) => ({
    label: op,
    insertText: `${op} `,
    detail: OPERATOR_DETAIL[op] ?? op,
    kind: "operator" as const,
  }));
  if (meta.allowIn) {
    out.push(
      { label: "IN", insertText: "IN (", detail: "Matches any in list", kind: "keyword" },
      { label: "NOT IN", insertText: "NOT IN (", detail: "Excludes all in list", kind: "keyword" }
    );
  }
  if (meta.supportsEmpty) {
    out.push(
      { label: "IS EMPTY", insertText: "IS EMPTY ", detail: "Has no value", kind: "keyword" },
      { label: "IS NOT EMPTY", insertText: "IS NOT EMPTY ", detail: "Has a value", kind: "keyword" }
    );
  }
  return out;
}

function operatorSuggestionsForCustomProperty(
  propertyType?: TOqlCustomProperty["propertyType"]
): Omit<TOqlSuggestion, "replaceStart" | "replaceEnd">[] {
  if (propertyType === "number") {
    return [
      { label: ">=", insertText: ">= ", detail: "At least", kind: "operator" },
      { label: "<=", insertText: "<= ", detail: "At most", kind: "operator" },
      { label: ">", insertText: "> ", detail: "Greater than", kind: "operator" },
      { label: "<", insertText: "< ", detail: "Less than", kind: "operator" },
      { label: "=", insertText: "= ", detail: "Equals", kind: "operator" },
      { label: "!=", insertText: "!= ", detail: "Not equal", kind: "operator" },
      { label: "IS EMPTY", insertText: "IS EMPTY ", detail: "Has no value", kind: "keyword" },
      { label: "IS NOT EMPTY", insertText: "IS NOT EMPTY ", detail: "Has a value", kind: "keyword" },
    ];
  }
  if (propertyType === "text") {
    return [
      { label: "~", insertText: "~ ", detail: "Contains text", kind: "operator" },
      { label: "!~", insertText: "!~ ", detail: "Does not contain text", kind: "operator" },
      { label: "=", insertText: "= ", detail: "Equals", kind: "operator" },
      { label: "!=", insertText: "!= ", detail: "Not equal", kind: "operator" },
      { label: "IS EMPTY", insertText: "IS EMPTY ", detail: "Has no value", kind: "keyword" },
      { label: "IS NOT EMPTY", insertText: "IS NOT EMPTY ", detail: "Has a value", kind: "keyword" },
    ];
  }
  return [
    { label: "=", insertText: "= ", detail: "Equals", kind: "operator" },
    { label: "!=", insertText: "!= ", detail: "Not equal", kind: "operator" },
    { label: "IN", insertText: "IN (", detail: "Matches any in list", kind: "keyword" },
    { label: "NOT IN", insertText: "NOT IN (", detail: "Excludes all in list", kind: "keyword" },
    { label: "~", insertText: "~ ", detail: "Contains", kind: "operator" },
    { label: "!~", insertText: "!~ ", detail: "Does not contain", kind: "operator" },
    { label: "IS EMPTY", insertText: "IS EMPTY ", detail: "Has no value", kind: "keyword" },
    { label: "IS NOT EMPTY", insertText: "IS NOT EMPTY ", detail: "Has a value", kind: "keyword" },
  ];
}

function valueSuggestionsForField(
  fieldTok: Token,
  context?: TOqlContext
): Omit<TOqlSuggestion, "replaceStart" | "replaceEnd">[] {
  if (fieldTok.kind === "CF_FIELD") {
    const prop = context?.customProperties?.find((p) => p.name.toLowerCase() === fieldTok.value.toLowerCase());
    if (!prop) return [];
    if (prop.propertyType === "person") {
      return [
        { label: "currentUser()", insertText: "currentUser()", detail: "Current signed-in user", kind: "function" },
        ...(context?.members ?? []).map((m) => ({
          label: m.label,
          insertText: quoteIfNeeded(m.subtitle ?? m.label),
          detail: m.subtitle,
          kind: "value" as const,
        })),
      ];
    }
    return (prop.options ?? []).map((opt) => ({
      label: opt,
      insertText: quoteIfNeeded(opt),
      detail: prop.name,
      kind: "value" as const,
    }));
  }

  const canonical = ALIAS_TO_CANONICAL[fieldTok.value.toLowerCase()];
  if (!canonical) return [];

  switch (canonical) {
    case "priority":
      return ["urgent", "high", "medium", "low", "none"].map((p) => ({
        label: p,
        insertText: p,
        detail: "Priority",
        kind: "value" as const,
      }));
    case "state_group":
      return ["backlog", "unstarted", "started", "completed", "cancelled"].map((g) => ({
        label: g,
        insertText: g,
        detail: "State group",
        kind: "value" as const,
      }));
    case "status":
      return (context?.states ?? []).map((s) => ({
        label: s.label,
        insertText: quoteIfNeeded(s.label),
        detail: s.subtitle ?? "State",
        kind: "value" as const,
      }));
    case "assignee":
    case "lead":
    case "reviewer":
    case "reporter":
    case "watcher":
    case "mention":
      return [
        { label: "currentUser()", insertText: "currentUser()", detail: "Current signed-in user", kind: "function" },
        ...(context?.members ?? []).map((m) => ({
          label: m.label,
          insertText: quoteIfNeeded(m.subtitle ?? m.label),
          detail: m.subtitle ?? "Member",
          kind: "value" as const,
        })),
      ];
    case "sprint":
      return [
        { label: "openSprints()", insertText: "openSprints()", detail: "Active cycles / sprints", kind: "function" },
        {
          label: "futureSprints()",
          insertText: "futureSprints()",
          detail: "Upcoming cycles / sprints",
          kind: "function",
        },
        {
          label: "closedSprints()",
          insertText: "closedSprints()",
          detail: "Completed cycles / sprints",
          kind: "function",
        },
        ...(context?.sprints ?? []).map((s) => ({
          label: s.label,
          insertText: quoteIfNeeded(s.label),
          detail: "Sprint",
          kind: "value" as const,
        })),
      ];
    case "epic":
    case "module":
      return (context?.epics ?? []).map((e) => ({
        label: e.label,
        insertText: quoteIfNeeded(e.label),
        detail: "Epic / Module",
        kind: "value" as const,
      }));
    case "label":
      return (context?.labels ?? []).map((l) => ({
        label: l.label,
        insertText: quoteIfNeeded(l.label),
        detail: "Label",
        kind: "value" as const,
      }));
    case "type":
      return (context?.issueTypes ?? []).map((t) => ({
        label: t.label,
        insertText: quoteIfNeeded(t.label),
        detail: "Work item type",
        kind: "value" as const,
      }));
    case "project":
      return (context?.projects ?? []).map((p) => ({
        label: p.subtitle ? `${p.subtitle} (${p.label})` : p.label,
        insertText: quoteIfNeeded(p.subtitle ?? p.label),
        detail: "Project",
        kind: "value" as const,
      }));
    case "created":
    case "updated":
    case "start_date":
    case "due":
    case "completed":
    case "actual_end_date":
    case "review_date":
      return [
        { label: "today()", insertText: "today()", detail: "Start/end of today", kind: "function" },
        { label: "now()", insertText: "now()", detail: "Current timestamp", kind: "function" },
        { label: "startOfWeek()", insertText: "startOfWeek()", detail: "Monday of this week", kind: "function" },
        { label: "endOfWeek()", insertText: "endOfWeek()", detail: "Sunday of this week", kind: "function" },
        { label: "startOfMonth()", insertText: "startOfMonth()", detail: "First day of month", kind: "function" },
        { label: "endOfMonth()", insertText: "endOfMonth()", detail: "Last day of month", kind: "function" },
        { label: "-7d", insertText: "-7d", detail: "7 days ago", kind: "value" },
        { label: "+7d", insertText: "+7d", detail: "7 days from now", kind: "value" },
      ];
    case "time_spent":
      return ["30m", "1h", "2h", "4h", "8h", "2d"].map((d) => ({
        label: d,
        insertText: d,
        detail: "Duration",
        kind: "value" as const,
      }));
    case "has_subtasks":
    case "subtask":
    case "has_work_logs":
    case "has_links":
    case "has_attachments":
    case "is_blocked":
      return [
        { label: "true", insertText: "true", detail: "Boolean", kind: "value" },
        { label: "false", insertText: "false", detail: "Boolean", kind: "value" },
      ];
    default:
      return [];
  }
}

export function getOqlSuggestions(query: string, cursor: number, context?: TOqlContext): TOqlSuggestion[] {
  const beforeCursor = query.slice(0, Math.max(0, Math.min(cursor, query.length)));
  const { prefix, replaceStart } = getFragmentBeforeCursor(beforeCursor, beforeCursor.length);
  const committedSlice = beforeCursor.slice(0, replaceStart);

  let tokens: Token[];
  try {
    tokens = tokenizeOql(committedSlice).filter((t) => t.kind !== "EOF");
  } catch {
    tokens = [];
  }

  const last = tokens[tokens.length - 1];
  const prev = tokens[tokens.length - 2];

  // Check if we're inside an ORDER BY clause
  const orderIdx = tokens.findIndex((t) => t.kind === "KEYWORD" && t.value === "ORDER");
  const inOrderBy = orderIdx !== -1;

  let candidates: Omit<TOqlSuggestion, "replaceStart" | "replaceEnd">[] = [];

  if (inOrderBy) {
    if (last?.kind === "KEYWORD" && (last.value === "BY" || last.value === "ORDER")) {
      candidates =
        last.value === "ORDER"
          ? [{ label: "BY", insertText: "BY ", kind: "keyword" }]
          : fieldSuggestions(context, true);
    } else if (last?.kind === "IDENT") {
      candidates = [
        { label: "DESC", insertText: "DESC", detail: "Descending", kind: "keyword" },
        { label: "ASC", insertText: "ASC", detail: "Ascending", kind: "keyword" },
      ];
    }
  } else if (
    !last ||
    last.kind === "LPAREN" ||
    (last.kind === "KEYWORD" && (last.value === "AND" || last.value === "OR" || last.value === "NOT"))
  ) {
    // Check if inside `IN (` -> expecting values instead of fields
    const openInField = findActiveInField(tokens);
    if (openInField && last?.kind === "LPAREN") {
      candidates = valueSuggestionsForField(openInField, context);
    } else {
      candidates = fieldSuggestions(context, false);
    }
  } else if (last.kind === "COMMA") {
    const openInField = findActiveInField(tokens);
    if (openInField) {
      candidates = valueSuggestionsForField(openInField, context);
    }
  } else if (
    (last.kind === "IDENT" || last.kind === "CF_FIELD") &&
    (!prev ||
      prev.kind === "LPAREN" ||
      (prev.kind === "KEYWORD" && (prev.value === "AND" || prev.value === "OR" || prev.value === "NOT")))
  ) {
    // Field was just entered -> suggest operators
    if (last.kind === "CF_FIELD") {
      const prop = context?.customProperties?.find((p) => p.name.toLowerCase() === last.value.toLowerCase());
      candidates = operatorSuggestionsForCustomProperty(prop?.propertyType);
    } else {
      const canonical = ALIAS_TO_CANONICAL[last.value.toLowerCase()];
      const meta = canonical ? META_BY_CANONICAL.get(canonical) : undefined;
      candidates = meta ? operatorSuggestionsForMeta(meta) : operatorSuggestionsForCustomProperty();
    }
  } else if (last.kind === "OP" || (last.kind === "KEYWORD" && last.value === "IN")) {
    if (prev && (prev.kind === "IDENT" || prev.kind === "CF_FIELD")) {
      candidates = valueSuggestionsForField(prev, context);
    } else if (prev?.kind === "KEYWORD" && prev.value === "NOT" && tokens[tokens.length - 3]) {
      candidates = valueSuggestionsForField(tokens[tokens.length - 3]!, context);
    }
  } else if (last.kind === "KEYWORD" && (last.value === "IS" || (last.value === "NOT" && prev?.value === "IS"))) {
    candidates =
      last.value === "IS"
        ? [
            { label: "EMPTY", insertText: "EMPTY ", kind: "keyword" },
            { label: "NOT EMPTY", insertText: "NOT EMPTY ", kind: "keyword" },
          ]
        : [{ label: "EMPTY", insertText: "EMPTY ", kind: "keyword" }];
  } else {
    // Complete predicate -> suggest logical combinators & ORDER BY
    candidates = [
      { label: "AND", insertText: "AND ", detail: "Combine with AND", kind: "keyword" },
      { label: "OR", insertText: "OR ", detail: "Combine with OR", kind: "keyword" },
      { label: "ORDER BY", insertText: "ORDER BY ", detail: "Sort results", kind: "keyword" },
    ];
  }

  const lowerPrefix = prefix.replace(/^["']/, "").toLowerCase();
  const filtered = lowerPrefix
    ? candidates.filter(
        (c) =>
          c.label.toLowerCase().includes(lowerPrefix) ||
          c.insertText.replace(/^["']/, "").toLowerCase().startsWith(lowerPrefix)
      )
    : candidates;

  const seen = new Set<string>();
  const deduped: typeof filtered = [];
  for (const item of filtered) {
    const key = `${item.kind}:${item.label.trim().toLowerCase()}`;
    if (seen.has(key)) continue;
    seen.add(key);
    deduped.push(item);
    if (deduped.length >= 14) break;
  }

  return deduped.map((c) => ({
    label: c.label,
    insertText: c.insertText,
    detail: c.detail,
    kind: c.kind,
    replaceStart,
    replaceEnd: beforeCursor.length,
  }));
}

function findActiveInField(tokens: Token[]): Token | null {
  let depth = 0;
  for (let i = tokens.length - 1; i >= 0; i -= 1) {
    const t = tokens[i]!;
    if (t.kind === "RPAREN") depth += 1;
    else if (t.kind === "LPAREN") {
      if (depth === 0) {
        const kw = tokens[i - 1];
        if (kw?.kind === "KEYWORD" && kw.value === "IN") {
          const maybeNot = tokens[i - 2];
          if (maybeNot?.kind === "KEYWORD" && maybeNot.value === "NOT") {
            return tokens[i - 3] ?? null;
          }
          return maybeNot ?? null;
        }
        return null;
      }
      depth -= 1;
    }
  }
  return null;
}

export function applyOqlSuggestion(
  query: string,
  suggestion: TOqlSuggestion
): { nextQuery: string; nextCursor: number } {
  const before = query.slice(0, suggestion.replaceStart);
  const after = query.slice(suggestion.replaceEnd);
  const needsLeadingSpace =
    before.length > 0 && !/\s$/.test(before) && !before.endsWith("(") && !suggestion.insertText.startsWith(",");
  const prefixPad = needsLeadingSpace ? " " : "";
  const nextQuery = `${before}${prefixPad}${suggestion.insertText}${after}`;
  const nextCursor = before.length + prefixPad.length + suggestion.insertText.length;
  return { nextQuery, nextCursor };
}

export type TOqlMemberCandidate = {
  id?: string;
  display_name?: string;
  first_name?: string;
  last_name?: string;
  email?: string;
  is_bot?: boolean;
};

/**
 * Build OQL autocomplete options for user fields, excluding bot accounts (e.g. the "Plane" seed bot)
 * and preferring the active project/workspace member list when available.
 */
export function buildOqlMemberOptions(
  memberMap: Record<string, TOqlMemberCandidate | undefined> | undefined,
  scopedMemberIds?: string[] | null
): TOqlEntityOption[] {
  const candidates =
    Array.isArray(scopedMemberIds) && scopedMemberIds.length > 0
      ? scopedMemberIds.map((id) => memberMap?.[id])
      : Object.values(memberMap ?? {});

  return candidates
    .filter((m): m is TOqlMemberCandidate & { id: string } => Boolean(m?.id && !m.is_bot))
    .map((m) => ({
      id: m.id,
      label: m.display_name || [m.first_name, m.last_name].filter(Boolean).join(" ") || m.email || m.id,
      subtitle: m.email || undefined,
    }));
}
