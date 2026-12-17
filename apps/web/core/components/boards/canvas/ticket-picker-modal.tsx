/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { Check, Link2, Loader2, Plus, Search, Ticket, X } from "lucide-react";
import { TOAST_TYPE, setToast } from "@plane/propel/toast";
import { cn } from "@plane/utils";
// services
import { boardService } from "@/services/board.service";
// types
import type { IBoardLinkedIssue, IBoardProjectOption, IBoardProjectStateOption } from "../types";

interface TicketPickerModalProps {
  isOpen: boolean;
  workspaceSlug: string;
  defaultProjectId: string | null;
  existingIssueIds: Set<string>;
  initialTab?: "link" | "create";
  initialCreateTitle?: string;
  convertingNodeLabel?: string | null;
  onClose: () => void;
  onLinkIssues: (issues: IBoardLinkedIssue[], projectStates: Record<string, IBoardProjectStateOption[]>) => void;
  onCreatedIssue: (issue: IBoardLinkedIssue, states: IBoardProjectStateOption[]) => void;
}

export function TicketPickerModal({
  isOpen,
  workspaceSlug,
  defaultProjectId,
  existingIssueIds,
  initialTab = "link",
  initialCreateTitle = "",
  convertingNodeLabel = null,
  onClose,
  onLinkIssues,
  onCreatedIssue,
}: TicketPickerModalProps) {
  const [tab, setTab] = useState<"link" | "create">(initialTab);
  const [projects, setProjects] = useState<IBoardProjectOption[]>([]);
  const [issues, setIssues] = useState<IBoardLinkedIssue[]>([]);
  const [isSearching, setIsSearching] = useState(false);

  // Link tab state
  const [query, setQuery] = useState("");
  const [filterProjectId, setFilterProjectId] = useState<string>(defaultProjectId || "");
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  // Create tab state
  const [createProjectId, setCreateProjectId] = useState<string>(defaultProjectId || "");
  const [createTitle, setCreateTitle] = useState(initialCreateTitle);
  const [createDescription, setCreateDescription] = useState("");
  const [createPriority, setCreatePriority] = useState("medium");
  const [createStateId, setCreateStateId] = useState("");
  const [isCreating, setIsCreating] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setTab(initialTab);
    setCreateTitle(initialCreateTitle);
    setCreateDescription("");
    setSelectedIds(new Set());
    if (defaultProjectId) {
      setFilterProjectId(defaultProjectId);
      setCreateProjectId(defaultProjectId);
    }
  }, [isOpen, initialTab, initialCreateTitle, defaultProjectId]);

  const fetchIssues = useCallback(
    async (q: string, projectId: string) => {
      setIsSearching(true);
      try {
        const res = await boardService.searchIssues(workspaceSlug, {
          q: q.trim() || undefined,
          project_id: projectId || undefined,
        });
        setIssues(res.issues);
        setProjects(res.projects);
        setCreateProjectId((prev) => {
          if (prev && res.projects.some((p) => p.id === prev)) return prev;
          return defaultProjectId && res.projects.some((p) => p.id === defaultProjectId)
            ? defaultProjectId
            : res.projects[0]?.id || "";
        });
      } catch {
        setToast({ type: TOAST_TYPE.ERROR, title: "Failed to load workspace tickets" });
      } finally {
        setIsSearching(false);
      }
    },
    [workspaceSlug, defaultProjectId]
  );

  useEffect(() => {
    if (!isOpen) return;
    const timer = window.setTimeout(() => {
      void fetchIssues(query, filterProjectId);
    }, 180);
    return () => window.clearTimeout(timer);
  }, [isOpen, query, filterProjectId, fetchIssues]);

  const activeCreateProject = useMemo(
    () => projects.find((p) => p.id === createProjectId) ?? projects[0],
    [projects, createProjectId]
  );

  useEffect(() => {
    if (!activeCreateProject) return;
    const def = activeCreateProject.states.find((s) => s.default) ?? activeCreateProject.states[0];
    setCreateStateId(def?.id || "");
  }, [activeCreateProject]);

  if (!isOpen) return null;

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const buildStateMap = () => {
    const stateMap: Record<string, IBoardProjectStateOption[]> = {};
    for (const proj of projects) {
      stateMap[proj.id] = proj.states;
    }
    return stateMap;
  };

  const handleConfirmLink = () => {
    const chosen = issues.filter((i) => selectedIds.has(i.id));
    if (chosen.length === 0) return;
    onLinkIssues(chosen, buildStateMap());
    onClose();
  };

  const handleQuickAddSingle = (issue: IBoardLinkedIssue) => {
    onLinkIssues([issue], buildStateMap());
    onClose();
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!createProjectId || !createTitle.trim() || isCreating) return;
    setIsCreating(true);
    try {
      const descHtml = createDescription.trim()
        ? `<p>${createDescription
            .trim()
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/\n/g, "</p><p>")}</p>`
        : "<p></p>";
      const res = await boardService.quickCreateIssue(workspaceSlug, {
        project_id: createProjectId,
        name: createTitle.trim(),
        description_html: descHtml,
        priority: createPriority,
        state_id: createStateId || null,
      });
      onCreatedIssue(res.issue, res.states);
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: `Created ${res.issue.identifier}`,
        message: convertingNodeLabel ? "Converted note to a live Plane work item." : "Added work item card to board.",
      });
      onClose();
    } catch (err: unknown) {
      const msg =
        err && typeof err === "object" && "error" in err
          ? String((err as { error?: string }).error)
          : "Could not create ticket";
      setToast({ type: TOAST_TYPE.ERROR, title: "Failed to create work item", message: msg });
    } finally {
      setIsCreating(false);
    }
  };

  return (
    <div
      role="presentation"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
      onClick={onClose}
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
      }}
      onMouseDown={(e) => e.stopPropagation()}
    >
      <div
        role="dialog"
        aria-modal="true"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => e.stopPropagation()}
        className="shadow-2xl flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-subtle bg-surface-1"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-subtle px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <span className="flex size-8 items-center justify-center rounded-lg bg-accent-subtle text-accent-primary">
              <Ticket className="size-4" />
            </span>
            <div>
              <h2 className="text-sm font-semibold text-primary">
                {convertingNodeLabel ? "Convert to Plane Work Item" : "Add Plane Work Items to Board"}
              </h2>
              <p className="text-[11px] text-tertiary">
                {convertingNodeLabel
                  ? "Create a real Plane ticket and replace this card in place while keeping its arrows"
                  : "Link existing workspace tickets or create a brand-new ticket directly on the canvas"}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-tertiary hover:bg-surface-2 hover:text-primary"
          >
            <X className="size-4" />
          </button>
        </div>

        {/* Tabs */}
        {!convertingNodeLabel && (
          <div className="flex gap-1 border-b border-subtle bg-surface-2/40 px-5 pt-2.5">
            <button
              type="button"
              onClick={() => setTab("link")}
              className={cn(
                "text-xs inline-flex items-center gap-1.5 border-b-2 px-3 pb-2.5 font-semibold transition-colors",
                tab === "link"
                  ? "border-accent-strong text-accent-primary"
                  : "border-transparent text-secondary hover:text-primary"
              )}
            >
              <Link2 className="size-3.5" />
              Link existing tickets
            </button>
            <button
              type="button"
              onClick={() => setTab("create")}
              className={cn(
                "text-xs inline-flex items-center gap-1.5 border-b-2 px-3 pb-2.5 font-semibold transition-colors",
                tab === "create"
                  ? "border-accent-strong text-accent-primary"
                  : "border-transparent text-secondary hover:text-primary"
              )}
            >
              <Plus className="size-3.5" />
              Create new ticket
            </button>
          </div>
        )}

        {/* Body */}
        {tab === "link" ? (
          <div className="flex min-h-0 flex-1 flex-col">
            {/* Search & project filter */}
            <div className="flex items-center gap-2 border-b border-subtle px-5 py-3">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-tertiary" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search by title or key (e.g. ENG-42)..."
                  className="text-xs h-9 w-full rounded-lg border border-subtle bg-surface-1 pr-3 pl-9 text-primary focus:border-accent-strong focus:outline-none"
                />
              </div>
              <select
                value={filterProjectId}
                onChange={(e) => setFilterProjectId(e.target.value)}
                className="text-xs h-9 max-w-[200px] rounded-lg border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none"
              >
                <option value="">All projects</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.identifier} - {p.name}
                  </option>
                ))}
              </select>
            </div>

            {/* Ticket list */}
            <div className="min-h-[260px] flex-1 overflow-y-auto px-3 py-2">
              {isSearching ? (
                <div className="text-xs flex h-48 items-center justify-center gap-2 text-tertiary">
                  <Loader2 className="size-4 animate-spin" />
                  Loading tickets...
                </div>
              ) : issues.length === 0 ? (
                <div className="flex h-48 flex-col items-center justify-center text-center">
                  <p className="text-xs font-medium text-secondary">No matching work items found</p>
                  <button
                    type="button"
                    onClick={() => {
                      setCreateTitle(query);
                      setTab("create");
                    }}
                    className="text-xs mt-2.5 inline-flex items-center gap-1 rounded-lg bg-accent-primary px-3 py-1.5 font-medium text-on-color hover:bg-accent-primary-hover"
                  >
                    <Plus className="size-3.5" />
                    Create &quot;{query || "new ticket"}&quot; instead
                  </button>
                </div>
              ) : (
                <div className="flex flex-col gap-1">
                  {issues.map((issue) => {
                    const isChecked = selectedIds.has(issue.id);
                    const alreadyOnBoard = existingIssueIds.has(issue.id);
                    return (
                      <button
                        key={issue.id}
                        type="button"
                        onClick={() => toggleSelect(issue.id)}
                        onDoubleClick={() => handleQuickAddSingle(issue)}
                        title="Click to select, or double-click to add straight to board"
                        className={cn(
                          "flex w-full items-center gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors",
                          isChecked
                            ? "border-accent-strong bg-accent-subtle/70"
                            : "border-transparent hover:bg-surface-2/70"
                        )}
                      >
                        <span
                          className={cn(
                            "flex size-4 flex-shrink-0 items-center justify-center rounded border",
                            isChecked
                              ? "border-accent-strong bg-accent-primary text-on-color"
                              : "border-strong bg-surface-1"
                          )}
                        >
                          {isChecked && <Check className="size-3" />}
                        </span>
                        <span className="text-xs w-20 flex-shrink-0 font-semibold text-secondary">
                          {issue.identifier}
                        </span>
                        <span className="text-xs min-w-0 flex-1 truncate font-medium text-primary">{issue.name}</span>
                        {alreadyOnBoard && (
                          <span className="flex-shrink-0 rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-medium text-tertiary">
                            On board
                          </span>
                        )}
                        <span
                          className="flex-shrink-0 rounded px-2 py-0.5 text-[10px] font-semibold"
                          style={{
                            backgroundColor: `${issue.state_color}22`,
                            color: issue.state_color,
                          }}
                        >
                          {issue.state_name}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Footer */}
            <div className="flex items-center justify-between border-t border-subtle px-5 py-3">
              <span className="text-xs text-tertiary">
                {selectedIds.size > 0
                  ? `${selectedIds.size} work item${selectedIds.size === 1 ? "" : "s"} selected`
                  : "Click to select, or double-click any ticket to place it right away"}
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="text-xs rounded-lg border border-subtle px-3.5 py-1.5 font-medium text-secondary hover:bg-surface-2"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={selectedIds.size === 0}
                  onClick={handleConfirmLink}
                  className="text-xs rounded-lg bg-accent-primary px-4 py-1.5 font-medium text-on-color hover:bg-accent-primary-hover disabled:opacity-45"
                >
                  Add {selectedIds.size > 0 ? `${selectedIds.size} ` : ""}to board
                </button>
              </div>
            </div>
          </div>
        ) : (
          <form onSubmit={(e) => void handleCreateSubmit(e)} className="flex flex-col gap-4 p-5">
            {projects.length === 0 ? (
              <p className="text-xs py-8 text-center text-tertiary">
                No accessible projects found in this workspace. Create or join a project first to add work items.
              </p>
            ) : (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="board-ticket-project" className="text-xs mb-1 block font-medium text-secondary">
                      Project
                    </label>
                    <select
                      id="board-ticket-project"
                      required
                      value={createProjectId}
                      onChange={(e) => setCreateProjectId(e.target.value)}
                      className="text-xs h-9 w-full rounded-lg border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none"
                    >
                      {projects.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.identifier} - {p.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label htmlFor="board-ticket-state" className="text-xs mb-1 block font-medium text-secondary">
                        State
                      </label>
                      <select
                        id="board-ticket-state"
                        value={createStateId}
                        onChange={(e) => setCreateStateId(e.target.value)}
                        className="text-xs h-9 w-full rounded-lg border border-subtle bg-surface-1 px-2 text-primary focus:border-accent-strong focus:outline-none"
                      >
                        {(activeCreateProject?.states ?? []).map((st) => (
                          <option key={st.id} value={st.id}>
                            {st.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label htmlFor="board-ticket-priority" className="text-xs mb-1 block font-medium text-secondary">
                        Priority
                      </label>
                      <select
                        id="board-ticket-priority"
                        value={createPriority}
                        onChange={(e) => setCreatePriority(e.target.value)}
                        className="text-xs h-9 w-full rounded-lg border border-subtle bg-surface-1 px-2 text-primary focus:border-accent-strong focus:outline-none"
                      >
                        <option value="urgent">Urgent</option>
                        <option value="high">High</option>
                        <option value="medium">Medium</option>
                        <option value="low">Low</option>
                        <option value="none">None</option>
                      </select>
                    </div>
                  </div>
                </div>

                <div>
                  <label htmlFor="board-ticket-title" className="text-xs mb-1 block font-medium text-secondary">
                    Work item title
                  </label>
                  <input
                    id="board-ticket-title"
                    type="text"
                    required
                    value={createTitle}
                    onChange={(e) => setCreateTitle(e.target.value)}
                    placeholder="e.g. Implement OAuth token rotation for API gateway"
                    className="text-sm h-9 w-full rounded-lg border border-subtle bg-surface-1 px-3 text-primary focus:border-accent-strong focus:outline-none"
                  />
                </div>

                <div>
                  <label htmlFor="board-ticket-desc" className="text-xs mb-1 block font-medium text-secondary">
                    Description (optional)
                  </label>
                  <textarea
                    id="board-ticket-desc"
                    rows={3}
                    value={createDescription}
                    onChange={(e) => setCreateDescription(e.target.value)}
                    placeholder="Add context, acceptance criteria, or notes from the board..."
                    className="text-xs w-full rounded-lg border border-subtle bg-surface-1 p-3 text-primary focus:border-accent-strong focus:outline-none"
                  />
                </div>

                <div className="flex justify-end gap-2 pt-1">
                  <button
                    type="button"
                    onClick={onClose}
                    className="text-xs rounded-lg border border-subtle px-3.5 py-2 font-medium text-secondary hover:bg-surface-2"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isCreating || !createTitle.trim()}
                    className="text-xs inline-flex items-center gap-1.5 rounded-lg bg-accent-primary px-4 py-2 font-medium text-on-color hover:bg-accent-primary-hover disabled:opacity-50"
                  >
                    {isCreating && <Loader2 className="size-3.5 animate-spin" />}
                    {convertingNodeLabel ? "Create & Replace Note" : "Create & Place on Board"}
                  </button>
                </div>
              </>
            )}
          </form>
        )}
      </div>
    </div>
  );
}
