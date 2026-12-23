/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { observer } from "mobx-react";
import { useNavigate } from "react-router";
import {
  Copy,
  Frame,
  LayoutGrid,
  Link2,
  List,
  Lock,
  MoreHorizontal,
  Pencil,
  Plus,
  Search,
  Shapes,
  Star,
  StickyNote,
  Ticket,
  Trash2,
  X,
} from "lucide-react";
import { TOAST_TYPE, setToast } from "@plane/propel/toast";
import { cn } from "@plane/utils";
// hooks
import { useProject } from "@/hooks/store/use-project";
// services
import { boardService } from "@/services/board.service";
// local
import { TemplatePreview } from "./template-preview";
import { BOARD_TEMPLATES } from "./templates";
import type { IBoardSummary } from "./types";
import { BOARD_ICON_COLORS } from "./types";

type TViewMode = "grid" | "list";
type TFilterMode = "all" | "starred";
type TSortMode = "updated" | "name" | "created";

function formatRelativeTime(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  const diffMs = Date.now() - date.getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

interface BoardsDashboardProps {
  workspaceSlug: string;
}

export const BoardsDashboard = observer(function BoardsDashboard({ workspaceSlug }: BoardsDashboardProps) {
  const navigate = useNavigate();
  const { workspaceProjectIds, getProjectById } = useProject();

  const [boards, setBoards] = useState<IBoardSummary[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isCreating, setIsCreating] = useState(false);

  const [search, setSearch] = useState("");
  const [filterMode, setFilterMode] = useState<TFilterMode>("all");
  const [projectFilter, setProjectFilter] = useState<string>("all");
  const [sortMode, setSortMode] = useState<TSortMode>("updated");
  const [viewMode, setViewMode] = useState<TViewMode>("grid");

  // Create modal state
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [newBoardName, setNewBoardName] = useState("");
  const [newBoardProjectId, setNewBoardProjectId] = useState<string>("");
  const [newBoardTemplateKey, setNewBoardTemplateKey] = useState<string>("blank");
  const [newBoardColor, setNewBoardColor] = useState<string>(BOARD_ICON_COLORS[0]);

  // Inline menu & rename state
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [renamingBoard, setRenamingBoard] = useState<{ id: string; name: string } | null>(null);

  const projects = useMemo(() => {
    return (workspaceProjectIds ?? [])
      .map((id) => getProjectById(id))
      .filter((p): p is NonNullable<typeof p> => Boolean(p))
      .toSorted((a, b) => a.name.localeCompare(b.name));
  }, [workspaceProjectIds, getProjectById]);

  const fetchBoards = useCallback(async () => {
    setIsLoading(true);
    try {
      const list = await boardService.listBoards(workspaceSlug);
      setBoards(list);
    } catch {
      setToast({
        type: TOAST_TYPE.ERROR,
        title: "Could not load boards",
        message: "Please try refreshing the page.",
      });
    } finally {
      setIsLoading(false);
    }
  }, [workspaceSlug]);

  useEffect(() => {
    void fetchBoards();
  }, [fetchBoards]);

  // Close dropdown menu when clicking outside
  useEffect(() => {
    if (!openMenuId) return;
    const handleOutside = () => setOpenMenuId(null);
    window.addEventListener("click", handleOutside);
    return () => window.removeEventListener("click", handleOutside);
  }, [openMenuId]);

  const filteredBoards = useMemo(() => {
    const q = search.trim().toLowerCase();
    const result = boards.filter((b) => {
      if (filterMode === "starred" && !b.is_starred) return false;
      if (projectFilter !== "all") {
        if (projectFilter === "workspace-only" && b.project_id !== null) return false;
        if (projectFilter !== "workspace-only" && b.project_id !== projectFilter) return false;
      }
      if (q) {
        const matchesName = b.name.toLowerCase().includes(q);
        const matchesDesc = (b.description || "").toLowerCase().includes(q);
        const matchesProj = (b.project_name || "").toLowerCase().includes(q);
        if (!matchesName && !matchesDesc && !matchesProj) return false;
      }
      return true;
    });

    result.sort((a, b) => {
      if (sortMode === "name") return a.name.localeCompare(b.name);
      if (sortMode === "created") {
        return new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime();
      }
      return new Date(b.updated_at || 0).getTime() - new Date(a.updated_at || 0).getTime();
    });

    return result;
  }, [boards, search, filterMode, projectFilter, sortMode]);

  const handleQuickCreateFromTemplate = async (templateKey: string) => {
    if (isCreating) return;
    const template = BOARD_TEMPLATES.find((t) => t.key === templateKey) ?? BOARD_TEMPLATES[0];
    setIsCreating(true);
    try {
      const created = await boardService.createBoard(workspaceSlug, {
        name: template.key === "blank" ? "Untitled board" : template.name,
        description: template.description,
        icon_color: template.iconColor,
        template_key: template.key,
        project_id: projectFilter !== "all" && projectFilter !== "workspace-only" ? projectFilter : null,
        data: template.createData(),
      });
      navigate(`/${workspaceSlug}/boards/${created.id}`);
    } catch {
      setToast({
        type: TOAST_TYPE.ERROR,
        title: "Failed to create board",
        message: "Please try again.",
      });
    } finally {
      setIsCreating(false);
    }
  };

  const handleCreateFromModal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isCreating) return;
    const template = BOARD_TEMPLATES.find((t) => t.key === newBoardTemplateKey) ?? BOARD_TEMPLATES[0];
    setIsCreating(true);
    try {
      const created = await boardService.createBoard(workspaceSlug, {
        name: newBoardName.trim() || (template.key === "blank" ? "Untitled board" : template.name),
        icon_color: newBoardColor,
        template_key: template.key,
        project_id: newBoardProjectId || null,
        data: template.createData(),
      });
      setCreateModalOpen(false);
      setNewBoardName("");
      navigate(`/${workspaceSlug}/boards/${created.id}`);
    } catch {
      setToast({
        type: TOAST_TYPE.ERROR,
        title: "Failed to create board",
        message: "Please check your inputs and try again.",
      });
    } finally {
      setIsCreating(false);
    }
  };

  const handleToggleStar = async (e: React.MouseEvent, board: IBoardSummary) => {
    e.stopPropagation();
    const nextStarred = !board.is_starred;
    setBoards((prev) => prev.map((b) => (b.id === board.id ? { ...b, is_starred: nextStarred } : b)));
    try {
      await boardService.updateBoard(workspaceSlug, board.id, { is_starred: nextStarred });
    } catch {
      setBoards((prev) => prev.map((b) => (b.id === board.id ? { ...b, is_starred: !nextStarred } : b)));
    }
  };

  const handleCopyLink = (e: React.MouseEvent, board: IBoardSummary) => {
    e.stopPropagation();
    setOpenMenuId(null);
    void navigator.clipboard.writeText(`${window.location.origin}/${workspaceSlug}/boards/${board.id}`);
    setToast({ type: TOAST_TYPE.SUCCESS, title: "Link copied" });
  };

  const handleDuplicate = async (e: React.MouseEvent, board: IBoardSummary) => {
    e.stopPropagation();
    setOpenMenuId(null);
    try {
      const copy = await boardService.duplicateBoard(workspaceSlug, board.id);
      setBoards((prev) => [copy, ...prev]);
      setToast({ type: TOAST_TYPE.SUCCESS, title: "Board duplicated" });
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Failed to duplicate board" });
    }
  };

  const handleDelete = async (e: React.MouseEvent, board: IBoardSummary) => {
    e.stopPropagation();
    setOpenMenuId(null);
    if (!window.confirm(`Delete "${board.name}"? This cannot be undone.`)) return;
    setBoards((prev) => prev.filter((b) => b.id !== board.id));
    try {
      await boardService.deleteBoard(workspaceSlug, board.id);
      setToast({ type: TOAST_TYPE.SUCCESS, title: "Board deleted" });
    } catch {
      void fetchBoards();
      setToast({ type: TOAST_TYPE.ERROR, title: "Failed to delete board" });
    }
  };

  const handleCommitRename = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!renamingBoard) return;
    const trimmed = renamingBoard.name.trim();
    if (!trimmed) {
      setRenamingBoard(null);
      return;
    }
    const targetId = renamingBoard.id;
    setBoards((prev) => prev.map((b) => (b.id === targetId ? { ...b, name: trimmed } : b)));
    setRenamingBoard(null);
    try {
      await boardService.updateBoard(workspaceSlug, targetId, { name: trimmed });
    } catch {
      void fetchBoards();
    }
  };

  return (
    <div className="mx-auto flex w-full max-w-[1360px] flex-col gap-7 px-6 py-6">
      {/* Miro-inspired quick-start templates strip */}
      <section className="rounded-xl border border-subtle bg-surface-2/60 p-5">
        <div className="mb-3.5 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-primary">Start from a template</h2>
            <p className="text-xs text-tertiary">
              Plan visually on an infinite canvas, then link or create Plane work items right on the board
            </p>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-3 lg:grid-cols-6">
          {BOARD_TEMPLATES.map((tpl) => (
            <button
              key={tpl.key}
              type="button"
              disabled={isCreating}
              onClick={() => void handleQuickCreateFromTemplate(tpl.key)}
              className="group flex flex-col text-left focus:outline-none disabled:opacity-60"
            >
              <div className="shadow-xs group-hover:shadow-sm relative h-24 w-full overflow-hidden rounded-lg border border-subtle bg-surface-1 transition-all group-hover:-translate-y-0.5 group-hover:border-accent-strong">
                <TemplatePreview templateKey={tpl.key} />
              </div>
              <span className="text-xs mt-2 truncate font-medium text-primary group-hover:text-accent-primary">
                {tpl.name}
              </span>
              <span className="truncate text-[11px] text-tertiary">{tpl.category}</span>
            </button>
          ))}
        </div>
      </section>

      {/* Boards header + toolbar */}
      <section className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-semibold text-primary">Boards in this workspace</h1>
            <span className="text-xs rounded-full bg-surface-2 px-2.5 py-0.5 font-medium text-secondary">
              {filteredBoards.length}
            </span>
          </div>
          <button
            type="button"
            onClick={() => {
              setNewBoardName("");
              setNewBoardTemplateKey("blank");
              setNewBoardProjectId(projectFilter !== "all" && projectFilter !== "workspace-only" ? projectFilter : "");
              setCreateModalOpen(true);
            }}
            className="text-xs shadow-xs inline-flex items-center gap-1.5 rounded-lg bg-accent-primary px-3.5 py-2 font-medium text-on-color transition-colors hover:bg-accent-primary/90"
          >
            <Plus className="size-4" />
            Create new
          </button>
        </div>

        {/* Filter, search, sort & view bar */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            {/* Search */}
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-tertiary" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search boards..."
                className="text-xs h-8 w-52 rounded-md border border-subtle bg-surface-1 pr-3 pl-8 text-primary placeholder:text-placeholder focus:border-accent-strong focus:outline-none"
              />
            </div>

            {/* All / Starred */}
            <div className="text-xs inline-flex rounded-md border border-subtle bg-surface-2/60 p-0.5">
              <button
                type="button"
                onClick={() => setFilterMode("all")}
                className={cn(
                  "rounded px-2.5 py-1 font-medium transition-colors",
                  filterMode === "all" ? "shadow-xs bg-surface-1 text-primary" : "text-secondary hover:text-primary"
                )}
              >
                All boards
              </button>
              <button
                type="button"
                onClick={() => setFilterMode("starred")}
                className={cn(
                  "inline-flex items-center gap-1 rounded px-2.5 py-1 font-medium transition-colors",
                  filterMode === "starred" ? "shadow-xs bg-surface-1 text-primary" : "text-secondary hover:text-primary"
                )}
              >
                <Star className="size-3" />
                Starred
              </button>
            </div>

            {/* Project filter */}
            <select
              value={projectFilter}
              onChange={(e) => setProjectFilter(e.target.value)}
              className="text-xs h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none"
            >
              <option value="all">All projects</option>
              <option value="workspace-only">Workspace-wide</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.identifier} - {p.name}
                </option>
              ))}
            </select>

            {/* Sort */}
            <select
              value={sortMode}
              onChange={(e) => setSortMode(e.target.value as TSortMode)}
              className="text-xs h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none"
            >
              <option value="updated">Sort: Last modified</option>
              <option value="name">Sort: Name (A-Z)</option>
              <option value="created">Sort: Created date</option>
            </select>
          </div>

          {/* Grid / List toggle */}
          <div className="inline-flex rounded-md border border-subtle bg-surface-2/60 p-0.5">
            <button
              type="button"
              title="Grid view"
              onClick={() => setViewMode("grid")}
              className={cn(
                "rounded p-1.5 transition-colors",
                viewMode === "grid" ? "shadow-xs bg-surface-1 text-primary" : "text-tertiary hover:text-primary"
              )}
            >
              <LayoutGrid className="size-3.5" />
            </button>
            <button
              type="button"
              title="List view"
              onClick={() => setViewMode("list")}
              className={cn(
                "rounded p-1.5 transition-colors",
                viewMode === "list" ? "shadow-xs bg-surface-1 text-primary" : "text-tertiary hover:text-primary"
              )}
            >
              <List className="size-3.5" />
            </button>
          </div>
        </div>

        {/* Boards listing */}
        {isLoading ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="h-52 animate-pulse rounded-xl border border-subtle bg-surface-2/60" />
            ))}
          </div>
        ) : filteredBoards.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-subtle bg-surface-2/30 px-6 py-16 text-center">
            <div className="mb-3 flex size-12 items-center justify-center rounded-xl bg-accent-primary/10 text-accent-primary">
              <Shapes className="size-6" />
            </div>
            <h3 className="text-sm font-semibold text-primary">
              {boards.length === 0 ? "No boards yet" : "No boards match your filters"}
            </h3>
            <p className="text-xs mt-1 max-w-sm text-tertiary">
              {boards.length === 0
                ? "Create your first infinite canvas whiteboard to plan sprints, draw architecture flows, and organize live Plane work items."
                : "Try clearing your search or switching back to All boards."}
            </p>
            {boards.length === 0 && (
              <button
                type="button"
                onClick={() => void handleQuickCreateFromTemplate("blank")}
                className="text-xs mt-4 inline-flex items-center gap-1.5 rounded-lg bg-accent-primary px-4 py-2 font-medium text-white hover:bg-accent-primary/90"
              >
                <Plus className="size-4" />
                Create blank board
              </button>
            )}
          </div>
        ) : viewMode === "grid" ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {filteredBoards.map((board) => {
              const summary = board.thumbnail_summary || {
                node_count: 0,
                ticket_count: 0,
                sticky_count: 0,
                frame_count: 0,
                colors: [],
              };
              return (
                <div
                  key={board.id}
                  role="presentation"
                  onClick={() => navigate(`/${workspaceSlug}/boards/${board.id}`)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      navigate(`/${workspaceSlug}/boards/${board.id}`);
                    }
                  }}
                  className="group hover:shadow-md relative flex cursor-pointer flex-col overflow-hidden rounded-xl border border-subtle bg-surface-1 transition-all hover:-translate-y-0.5 hover:border-strong"
                >
                  {/* Dotted mini-canvas preview */}
                  <div
                    className="relative flex h-32 w-full flex-col justify-between overflow-hidden border-b border-subtle p-3.5"
                    style={{
                      backgroundImage: "radial-gradient(circle, rgba(148,163,184,0.35) 1px, transparent 1px)",
                      backgroundSize: "14px 14px",
                    }}
                  >
                    <div className="flex items-start justify-between">
                      <span
                        className="shadow-xs flex size-8 items-center justify-center rounded-lg text-white"
                        style={{ backgroundColor: board.icon_color || "#3F76FF" }}
                      >
                        <Shapes className="size-4" />
                      </span>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={(e) => void handleToggleStar(e, board)}
                          className={cn(
                            "rounded-md p-1 transition-colors",
                            board.is_starred
                              ? "text-warning-primary"
                              : "text-tertiary opacity-0 group-hover:opacity-100 hover:bg-surface-2"
                          )}
                          title={board.is_starred ? "Unstar" : "Star board"}
                        >
                          <Star className={cn("size-4", board.is_starred && "fill-current")} />
                        </button>
                        <div className="relative">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setOpenMenuId(openMenuId === board.id ? null : board.id);
                            }}
                            className="rounded-md p-1 text-tertiary opacity-0 group-hover:opacity-100 hover:bg-surface-2 hover:text-primary"
                          >
                            <MoreHorizontal className="size-4" />
                          </button>
                          {openMenuId === board.id && (
                            <div
                              role="menu"
                              onClick={(e) => e.stopPropagation()}
                              onKeyDown={(e) => e.stopPropagation()}
                              className="shadow-lg absolute top-7 right-0 z-30 w-40 rounded-lg border border-subtle bg-surface-1 py-1"
                            >
                              <button
                                type="button"
                                onClick={() => {
                                  setOpenMenuId(null);
                                  setRenamingBoard({ id: board.id, name: board.name });
                                }}
                                className="text-xs flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
                              >
                                <Pencil className="size-3.5 text-secondary" />
                                Rename
                              </button>
                              <button
                                type="button"
                                onClick={(e) => handleCopyLink(e, board)}
                                className="text-xs flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
                              >
                                <Link2 className="size-3.5 text-secondary" />
                                Copy link
                              </button>
                              <button
                                type="button"
                                onClick={(e) => void handleDuplicate(e, board)}
                                className="text-xs flex w-full items-center gap-2 px-3 py-1.5 text-left text-primary hover:bg-surface-2"
                              >
                                <Copy className="size-3.5 text-secondary" />
                                Duplicate
                              </button>
                              <button
                                type="button"
                                onClick={(e) => void handleDelete(e, board)}
                                className="text-xs flex w-full items-center gap-2 px-3 py-1.5 text-left text-danger-primary hover:bg-surface-2"
                              >
                                <Trash2 className="size-3.5" />
                                Delete
                              </button>
                            </div>
                          )}
                        </div>
                      </div>
                    </div>

                    {/* Visual swatches & counts */}
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1">
                        {(summary.colors || []).slice(0, 5).map((color) => (
                          <span
                            key={color}
                            className="shadow-2xs size-3.5 rounded-sm border border-black/10"
                            style={{ backgroundColor: color }}
                          />
                        ))}
                      </div>
                      <div className="flex items-center gap-2 text-[11px] font-medium text-secondary">
                        {summary.ticket_count > 0 && (
                          <span className="shadow-2xs inline-flex items-center gap-0.5 rounded bg-surface-1/90 px-1.5 py-0.5 text-accent-primary">
                            <Ticket className="size-3" />
                            {summary.ticket_count}
                          </span>
                        )}
                        {summary.sticky_count > 0 && (
                          <span className="shadow-2xs inline-flex items-center gap-0.5 rounded bg-surface-1/90 px-1.5 py-0.5">
                            <StickyNote className="size-3" />
                            {summary.sticky_count}
                          </span>
                        )}
                        {summary.frame_count > 0 && (
                          <span className="shadow-2xs inline-flex items-center gap-0.5 rounded bg-surface-1/90 px-1.5 py-0.5">
                            <Frame className="size-3" />
                            {summary.frame_count}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Card Footer */}
                  <div className="flex flex-col gap-1.5 p-3.5">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-sm truncate font-semibold text-primary">{board.name}</h3>
                      <div className="flex flex-shrink-0 items-center gap-1">
                        {!board.is_public && (
                          <span
                            className="inline-flex items-center rounded bg-surface-2 p-1 text-tertiary"
                            title="Private: only the owner can see this board"
                          >
                            <Lock className="size-3" />
                          </span>
                        )}
                        {board.project_identifier && (
                          <span className="rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold text-secondary">
                            {board.project_identifier}
                          </span>
                        )}
                      </div>
                    </div>
                    <p className="truncate text-[11px] text-tertiary">
                      Updated {formatRelativeTime(board.updated_at)}
                      {board.updated_by_name ? ` by ${board.updated_by_name}` : ""}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          /* Miro-inspired List View */
          <div className="overflow-hidden rounded-xl border border-subtle bg-surface-1">
            <table className="text-xs w-full text-left">
              <thead className="border-b border-subtle bg-surface-2/60 text-[11px] font-medium text-tertiary">
                <tr>
                  <th className="px-4 py-2.5">Name</th>
                  <th className="px-4 py-2.5">Project</th>
                  <th className="px-4 py-2.5">Contents</th>
                  <th className="px-4 py-2.5">Last modified</th>
                  <th className="px-4 py-2.5">Owner</th>
                  <th className="w-20 px-4 py-2.5 text-right" />
                </tr>
              </thead>
              <tbody className="divide-y divide-subtle">
                {filteredBoards.map((board) => {
                  const summary = board.thumbnail_summary || {
                    node_count: 0,
                    ticket_count: 0,
                    sticky_count: 0,
                    frame_count: 0,
                    colors: [],
                  };
                  return (
                    <tr
                      key={board.id}
                      onClick={() => navigate(`/${workspaceSlug}/boards/${board.id}`)}
                      className="group cursor-pointer transition-colors hover:bg-surface-2/50"
                    >
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-3">
                          <span
                            className="flex size-7 flex-shrink-0 items-center justify-center rounded-md text-white"
                            style={{ backgroundColor: board.icon_color || "#3F76FF" }}
                          >
                            <Shapes className="size-3.5" />
                          </span>
                          <div className="min-w-0">
                            <p className="text-sm flex items-center gap-1.5 truncate font-medium text-primary">
                              {board.name}
                              {!board.is_public && (
                                <span className="flex-shrink-0 text-tertiary" title="Private">
                                  <Lock className="size-3" />
                                </span>
                              )}
                            </p>
                            {board.description && (
                              <p className="truncate text-[11px] text-tertiary">{board.description}</p>
                            )}
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-secondary">
                        {board.project_identifier ? (
                          <span className="rounded bg-surface-2 px-2 py-0.5 text-[11px] font-medium">
                            {board.project_identifier}
                          </span>
                        ) : (
                          <span className="text-tertiary">Workspace</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-secondary">
                        <div className="flex items-center gap-2.5 text-[11px]">
                          <span>{summary.node_count} items</span>
                          {summary.ticket_count > 0 && (
                            <span className="inline-flex items-center gap-1 font-medium text-accent-primary">
                              <Ticket className="size-3" />
                              {summary.ticket_count} tickets
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-secondary">{formatRelativeTime(board.updated_at)}</td>
                      <td className="px-4 py-3 text-secondary">{board.created_by_name || "-"}</td>
                      <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={(e) => void handleToggleStar(e, board)}
                            className={cn(
                              "rounded p-1 hover:bg-surface-2",
                              board.is_starred ? "text-warning-primary" : "text-tertiary"
                            )}
                          >
                            <Star className={cn("size-3.5", board.is_starred && "fill-current")} />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => handleCopyLink(e, board)}
                            title="Copy link"
                            className="rounded p-1 text-tertiary hover:bg-surface-2 hover:text-primary"
                          >
                            <Link2 className="size-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => void handleDuplicate(e, board)}
                            title="Duplicate"
                            className="rounded p-1 text-tertiary hover:bg-surface-2 hover:text-primary"
                          >
                            <Copy className="size-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => void handleDelete(e, board)}
                            title="Delete"
                            className="rounded p-1 text-tertiary hover:bg-surface-2 hover:text-danger-primary"
                          >
                            <Trash2 className="size-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Create Board Modal */}
      {createModalOpen && (
        <div
          role="presentation"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-xs"
          onClick={() => setCreateModalOpen(false)}
          onKeyDown={(e) => {
            if (e.key === "Escape") setCreateModalOpen(false);
          }}
        >
          <form
            onSubmit={(e) => void handleCreateFromModal(e)}
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => e.stopPropagation()}
            className="shadow-2xl w-full max-w-lg rounded-xl border border-subtle bg-surface-1 p-5"
          >
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-base font-semibold text-primary">Create new board</h2>
              <button
                type="button"
                onClick={() => setCreateModalOpen(false)}
                className="rounded-md p-1 text-tertiary hover:bg-surface-2 hover:text-primary"
              >
                <X className="size-4" />
              </button>
            </div>

            <div className="flex flex-col gap-4">
              <div>
                <label htmlFor="create-board-name" className="text-xs mb-1 block font-medium text-secondary">
                  Board name
                </label>
                <input
                  id="create-board-name"
                  type="text"
                  value={newBoardName}
                  onChange={(e) => setNewBoardName(e.target.value)}
                  placeholder="e.g. Q3 Architecture & Sprint Planning"
                  className="text-sm h-9 w-full rounded-lg border border-subtle bg-surface-1 px-3 text-primary focus:border-accent-strong focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="create-board-project" className="text-xs mb-1 block font-medium text-secondary">
                    Link to project (optional)
                  </label>
                  <select
                    id="create-board-project"
                    value={newBoardProjectId}
                    onChange={(e) => setNewBoardProjectId(e.target.value)}
                    className="text-xs h-9 w-full rounded-lg border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none"
                  >
                    <option value="">Workspace-wide</option>
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.identifier} - {p.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <span className="text-xs mb-1 block font-medium text-secondary">Board badge color</span>
                  <div className="flex h-9 items-center gap-1.5">
                    {BOARD_ICON_COLORS.map((color) => (
                      <button
                        key={color}
                        type="button"
                        onClick={() => setNewBoardColor(color)}
                        className={cn(
                          "size-6 rounded-full transition-transform",
                          newBoardColor === color && "ring-accent-primary scale-110 ring-2 ring-offset-2"
                        )}
                        style={{ backgroundColor: color }}
                      />
                    ))}
                  </div>
                </div>
              </div>

              <div>
                <span className="text-xs mb-1.5 block font-medium text-secondary">Template</span>
                <div className="grid grid-cols-3 gap-2">
                  {BOARD_TEMPLATES.map((tpl) => (
                    <button
                      key={tpl.key}
                      type="button"
                      onClick={() => setNewBoardTemplateKey(tpl.key)}
                      className={cn(
                        "rounded-lg border p-2 text-left transition-colors",
                        newBoardTemplateKey === tpl.key
                          ? "border-accent-primary bg-accent-primary/5"
                          : "border-subtle hover:border-strong"
                      )}
                    >
                      <p className="text-xs truncate font-medium text-primary">{tpl.name}</p>
                      <p className="truncate text-[10px] text-tertiary">{tpl.category}</p>
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCreateModalOpen(false)}
                className="text-xs rounded-lg border border-subtle px-3.5 py-2 font-medium text-secondary hover:bg-surface-2"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isCreating}
                className="text-xs rounded-lg bg-accent-primary px-4 py-2 font-medium text-white hover:bg-accent-primary/90 disabled:opacity-50"
              >
                {isCreating ? "Creating..." : "Create board"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Rename Modal */}
      {renamingBoard && (
        <div
          role="presentation"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-xs"
          onClick={() => setRenamingBoard(null)}
          onKeyDown={(e) => {
            if (e.key === "Escape") setRenamingBoard(null);
          }}
        >
          <form
            onSubmit={(e) => void handleCommitRename(e)}
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => e.stopPropagation()}
            className="shadow-2xl w-full max-w-sm rounded-xl border border-subtle bg-surface-1 p-5"
          >
            <h3 className="text-sm mb-3 font-semibold text-primary">Rename board</h3>
            <input
              type="text"
              value={renamingBoard.name}
              onChange={(e) => setRenamingBoard({ ...renamingBoard, name: e.target.value })}
              className="text-sm h-9 w-full rounded-lg border border-subtle bg-surface-1 px-3 text-primary focus:border-accent-strong focus:outline-none"
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRenamingBoard(null)}
                className="text-xs rounded-lg border border-subtle px-3 py-1.5 font-medium text-secondary hover:bg-surface-2"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="text-xs rounded-lg bg-accent-primary px-3.5 py-1.5 font-medium text-white hover:bg-accent-primary/90"
              >
                Save
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
});
