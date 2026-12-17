/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { observer } from "mobx-react";
import { useNavigate } from "react-router";
import {
  ArrowLeft,
  Calendar,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  ExternalLink,
  Globe,
  Loader2,
  Lock,
  Plus,
  RefreshCw,
  Search,
  Shapes,
  Sparkles,
  Ticket,
  Trash2,
} from "lucide-react";
import { TOAST_TYPE, setToast } from "@plane/propel/toast";
import { cn } from "@plane/utils";
// services
import { boardService } from "@/services/board.service";
import { meetingService } from "@/services/meeting.service";
// types
import type { IBoardSummary } from "@/components/boards/types";
import type { IMeetingActionItem, IMeetingDetail } from "./types";

function formatTimestamp(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function stripHtmlPreview(html: string): string {
  return html
    .replace(/<h[1-6][^>]*>/gi, "\n")
    .replace(/<\/h[1-6]>/gi, ":\n")
    .replace(/<li[^>]*>/gi, "- ")
    .replace(/<\/(p|li|blockquote|div)>/gi, "\n")
    .replace(/<[^>]+>/g, "")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function plainTextToHtml(text: string): string {
  const lines = text
    .split(/\n+/)
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length === 0) return "<p></p>";
  return lines
    .map((line) => {
      const safe = line.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
      return `<p>${safe}</p>`;
    })
    .join("");
}

interface MeetingDetailViewProps {
  workspaceSlug: string;
  meetingId: string;
}

export const MeetingDetailView = observer(function MeetingDetailView({
  workspaceSlug,
  meetingId,
}: MeetingDetailViewProps) {
  const navigate = useNavigate();
  const [meeting, setMeeting] = useState<IMeetingDetail | null>(null);
  const [boards, setBoards] = useState<IBoardSummary[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isCreatingTickets, setIsCreatingTickets] = useState(false);
  const [isUpdatingVisibility, setIsUpdatingVisibility] = useState(false);

  const [actionItems, setActionItems] = useState<IMeetingActionItem[]>([]);
  const [expandedItemId, setExpandedItemId] = useState<string | null>(null);
  const [defaultProjectId, setDefaultProjectId] = useState<string>("");
  const [dropBoardId, setDropBoardId] = useState<string>("");

  // Transcript panel
  const [transcriptSearch, setTranscriptSearch] = useState("");
  const [editingTranscript, setEditingTranscript] = useState(false);
  const [transcriptDraft, setTranscriptDraft] = useState("");

  const loadMeeting = useCallback(async () => {
    setIsLoading(true);
    try {
      const [detail, boardList] = await Promise.all([
        meetingService.getMeeting(workspaceSlug, meetingId),
        boardService.listBoards(workspaceSlug).catch(() => []),
      ]);
      setMeeting(detail);
      setActionItems(detail.action_items || []);
      setTranscriptDraft(detail.transcript || "");
      setDefaultProjectId(detail.project_id || detail.projects[0]?.id || "");
      setDropBoardId(detail.board_id || "");
      setBoards(boardList);
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Meeting not found" });
      navigate(`/${workspaceSlug}/meetings`);
    } finally {
      setIsLoading(false);
    }
  }, [workspaceSlug, meetingId, navigate]);

  useEffect(() => {
    void loadMeeting();
  }, [loadMeeting]);

  const uncreatedSelectedCount = useMemo(
    () => actionItems.filter((item) => !item.issue_id && item.selected).length,
    [actionItems]
  );

  const createdCount = useMemo(() => actionItems.filter((item) => Boolean(item.issue_id)).length, [actionItems]);

  const updateItem = (id: string, patch: Partial<IMeetingActionItem>) => {
    setActionItems((prev) => prev.map((item) => (item.id === id ? { ...item, ...patch } : item)));
  };

  const removeItem = (id: string) => {
    setActionItems((prev) => prev.filter((item) => item.id !== id));
  };

  const addBlankActionItem = () => {
    const newItem: IMeetingActionItem = {
      id: `ai-${Date.now().toString(36)}`,
      title: "",
      description_html: `<p>Follow-up task from meeting: ${meeting?.title || "Meeting"}.</p>`,
      priority: "medium",
      assignee_id: null,
      assignee_name: "",
      target_date: null,
      quote: "",
      selected: true,
      project_id: defaultProjectId || null,
      issue_id: null,
      issue_identifier: null,
    };
    setActionItems((prev) => [...prev, newItem]);
    setExpandedItemId(newItem.id);
  };

  const handleReanalyze = async () => {
    if (!meeting || isAnalyzing) return;
    setIsAnalyzing(true);
    try {
      const updated = await meetingService.finalizeMeeting(workspaceSlug, meeting.id, {
        transcript: transcriptDraft,
        replace_transcript: true,
        project_id: defaultProjectId || null,
        auto_create_tickets: false,
      });
      setMeeting(updated);
      setActionItems(updated.action_items || []);
      setEditingTranscript(false);
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: "Meeting re-analyzed",
        message: `Generated summary and ${updated.action_item_count} action items.`,
      });
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not re-analyze transcript" });
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleCreateSelectedTickets = async () => {
    if (!meeting || isCreatingTickets) return;
    const selectedIds = actionItems.filter((i) => !i.issue_id && i.selected && i.title.trim()).map((i) => i.id);
    if (selectedIds.length === 0) {
      setToast({ type: TOAST_TYPE.WARNING, title: "Select at least one action item with a title" });
      return;
    }
    if (!defaultProjectId && actionItems.some((i) => selectedIds.includes(i.id) && !i.project_id)) {
      setToast({ type: TOAST_TYPE.WARNING, title: "Select a target Plane project first" });
      return;
    }

    setIsCreatingTickets(true);
    try {
      const res = await meetingService.createTickets(workspaceSlug, meeting.id, {
        item_ids: selectedIds,
        project_id: defaultProjectId || null,
        board_id: dropBoardId || false,
        action_items: actionItems,
      });
      setMeeting(res);
      setActionItems(res.action_items || []);
      const count = res.created_issues?.length ?? 0;
      const placed = res.board_placed_count ?? 0;
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: `Created ${count} Plane ticket${count === 1 ? "" : "s"}`,
        message: placed > 0 ? `Also placed ${placed} ticket card(s) onto your Miro Board.` : undefined,
      });
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Failed to create tickets" });
    } finally {
      setIsCreatingTickets(false);
    }
  };

  const handleCopyTranscript = () => {
    if (!meeting?.transcript) return;
    void navigator.clipboard.writeText(meeting.transcript);
    setToast({ type: TOAST_TYPE.SUCCESS, title: "Transcript copied" });
  };

  const handleSetVisibility = async (nextPublic: boolean) => {
    if (!meeting || isUpdatingVisibility || meeting.is_public === nextPublic) return;
    setIsUpdatingVisibility(true);
    try {
      const updated = await meetingService.updateMeeting(workspaceSlug, meeting.id, { is_public: nextPublic });
      setMeeting(updated);
      setToast({
        type: TOAST_TYPE.SUCCESS,
        title: nextPublic ? "Meeting is now Public" : "Meeting is now Private",
        message: nextPublic
          ? "Everyone in this workspace can now see this meeting."
          : "Only you can see this meeting now.",
      });
    } catch {
      setToast({ type: TOAST_TYPE.ERROR, title: "Could not update meeting visibility" });
    } finally {
      setIsUpdatingVisibility(false);
    }
  };

  if (isLoading || !meeting) {
    return (
      <div className="text-xs flex h-64 items-center justify-center gap-2 text-tertiary">
        <Loader2 className="size-4 animate-spin text-accent-primary" />
        Loading meeting...
      </div>
    );
  }

  const filteredSegments = (meeting.transcript_segments || []).filter((seg) =>
    transcriptSearch.trim() ? seg.text.toLowerCase().includes(transcriptSearch.trim().toLowerCase()) : true
  );

  return (
    <div className="mx-auto flex w-full max-w-[1360px] flex-col gap-5 px-6 py-5">
      {/* Top Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-subtle bg-surface-1 p-4">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={() => navigate(`/${workspaceSlug}/meetings`)}
            className="flex size-8 flex-shrink-0 items-center justify-center rounded-lg border border-subtle text-secondary hover:bg-surface-2 hover:text-primary"
          >
            <ArrowLeft className="size-4" />
          </button>
          <div className="min-w-0">
            <h1 className="text-base truncate font-semibold text-primary">{meeting.title}</h1>
            <div className="mt-0.5 flex flex-wrap items-center gap-2.5 text-[11px] text-tertiary">
              <span className="inline-flex items-center gap-1">
                <Clock className="size-3" />
                {meeting.created_at ? new Date(meeting.created_at).toLocaleString() : ""}
                {meeting.duration_seconds > 0 ? ` (${formatTimestamp(meeting.duration_seconds)})` : ""}
              </span>
              {meeting.transcription_provider && (
                <span className="rounded bg-surface-2 px-1.5 py-0.5 font-medium text-secondary">
                  Source: {meeting.transcription_provider.replace("_", " ")}
                </span>
              )}
              {meeting.summary_model && (
                <span className="rounded bg-accent-subtle px-1.5 py-0.5 font-medium text-accent-primary">
                  AI: {meeting.summary_model}
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {meeting.can_change_visibility ? (
            <div className="text-xs inline-flex h-8 items-center rounded-lg border border-subtle bg-surface-2/60 p-0.5">
              <button
                type="button"
                disabled={isUpdatingVisibility}
                onClick={() => void handleSetVisibility(false)}
                title="Private: only you can see this meeting"
                className={cn(
                  "inline-flex h-full items-center gap-1 rounded-md px-2.5 text-[11px] font-medium transition-colors",
                  !meeting.is_public ? "shadow-xs bg-surface-1 text-primary" : "text-tertiary hover:text-primary"
                )}
              >
                <Lock className="size-3" />
                Private
              </button>
              <button
                type="button"
                disabled={isUpdatingVisibility}
                onClick={() => void handleSetVisibility(true)}
                title="Public: anyone in this workspace can see this meeting"
                className={cn(
                  "inline-flex h-full items-center gap-1 rounded-md px-2.5 text-[11px] font-medium transition-colors",
                  meeting.is_public
                    ? "shadow-xs bg-success-subtle text-success-primary"
                    : "text-tertiary hover:text-primary"
                )}
              >
                <Globe className="size-3" />
                Public
              </button>
            </div>
          ) : (
            <span className="inline-flex h-8 items-center gap-1 rounded-lg border border-subtle bg-success-subtle px-2.5 text-[11px] font-medium text-success-primary">
              <Globe className="size-3" />
              Public
            </span>
          )}
          {meeting.board_id && (
            <button
              type="button"
              onClick={() => navigate(`/${workspaceSlug}/boards/${meeting.board_id}`)}
              className="text-xs inline-flex h-8 items-center gap-1.5 rounded-lg border border-subtle bg-surface-1 px-3 font-medium text-accent-primary hover:bg-accent-subtle"
            >
              <Shapes className="size-3.5" />
              Open Board
            </button>
          )}
          <button
            type="button"
            disabled={isAnalyzing}
            onClick={() => void handleReanalyze()}
            className="text-xs inline-flex h-8 items-center gap-1.5 rounded-lg border border-subtle bg-surface-1 px-3 font-medium text-primary hover:bg-surface-2 disabled:opacity-50"
          >
            <RefreshCw className={cn("size-3.5", isAnalyzing && "animate-spin")} />
            Re-analyze
          </button>
        </div>
      </div>

      {/* Main Split Grid */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left 8 cols: Summary + Action Items -> Plane Tickets */}
        <div className="flex flex-col gap-5 lg:col-span-8">
          {/* Executive Summary Card */}
          <section className="rounded-xl border border-subtle bg-surface-1 p-5">
            <div className="mb-3 flex items-center gap-2">
              <Sparkles className="size-4 text-accent-primary" />
              <h2 className="text-sm font-semibold text-primary">AI Meeting Summary</h2>
            </div>

            <p className="text-xs leading-relaxed text-primary">
              {meeting.summary ||
                "No summary generated yet. Add or edit the transcript on the right and click Re-analyze."}
            </p>

            {meeting.key_decisions && meeting.key_decisions.length > 0 && (
              <div className="mt-4 rounded-lg border border-subtle bg-surface-2/40 p-3.5">
                <h3 className="text-xs mb-2 font-semibold text-primary">Key Decisions</h3>
                <ul className="text-xs flex flex-col gap-1.5 text-secondary">
                  {meeting.key_decisions.map((decision) => (
                    <li key={decision} className="flex items-start gap-2">
                      <CheckCircle2 className="mt-0.5 size-3.5 flex-shrink-0 text-success-primary" />
                      <span>{decision}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {meeting.topics && meeting.topics.length > 0 && (
              <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
                {meeting.topics.map((topic) => (
                  <div key={topic.title} className="rounded-lg border border-subtle bg-surface-2/30 p-3">
                    <h4 className="text-xs mb-1.5 font-semibold text-primary">{topic.title}</h4>
                    <ul className="list-disc space-y-1 pl-4 text-[11px] text-secondary">
                      {topic.points.map((pt) => (
                        <li key={pt}>{pt}</li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Action Items -> Plane Tickets Workbench */}
          <section className="rounded-xl border border-subtle bg-surface-1 p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm flex items-center gap-2 font-semibold text-primary">
                  <Ticket className="size-4 text-accent-primary" />
                  Action Items to Plane Tickets
                  <span className="rounded-full bg-surface-2 px-2 py-0.5 text-[11px] font-medium text-secondary">
                    {createdCount}/{actionItems.length} created
                  </span>
                </h2>
                <p className="mt-0.5 text-[11px] text-tertiary">
                  Review, refine descriptions, assign owners, and turn checked items into real Plane work items.
                </p>
              </div>

              <button
                type="button"
                onClick={addBlankActionItem}
                className="text-xs inline-flex h-8 items-center gap-1 rounded-lg border border-subtle bg-surface-1 px-2.5 font-medium text-primary hover:bg-surface-2"
              >
                <Plus className="size-3.5" />
                Add item
              </button>
            </div>

            {/* Batch Creation Controls */}
            <div className="mb-4 flex flex-wrap items-end justify-between gap-3 rounded-xl border border-subtle bg-surface-2/50 p-3">
              <div className="flex flex-wrap items-center gap-3">
                <div>
                  <label htmlFor="detail-default-project" className="mb-1 block text-[10px] font-medium text-secondary">
                    Target Plane Project
                  </label>
                  <select
                    id="detail-default-project"
                    value={defaultProjectId}
                    onChange={(e) => {
                      const nextPid = e.target.value;
                      setDefaultProjectId(nextPid);
                      setActionItems((prev) =>
                        prev.map((it) => (!it.issue_id && !it.project_id ? { ...it, project_id: nextPid } : it))
                      );
                    }}
                    className="text-xs h-8 rounded-lg border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none"
                  >
                    <option value="">Select project...</option>
                    {meeting.projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.identifier} - {p.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="detail-drop-board" className="mb-1 block text-[10px] font-medium text-secondary">
                    Also drop tickets onto Board (optional)
                  </label>
                  <select
                    id="detail-drop-board"
                    value={dropBoardId}
                    onChange={(e) => setDropBoardId(e.target.value)}
                    className="text-xs h-8 rounded-lg border border-subtle bg-surface-1 px-2.5 text-primary focus:border-accent-strong focus:outline-none"
                  >
                    <option value="">Do not drop on board</option>
                    {boards.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <button
                type="button"
                disabled={isCreatingTickets || uncreatedSelectedCount === 0}
                onClick={() => void handleCreateSelectedTickets()}
                className="text-xs shadow-xs inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent-primary px-4 font-semibold text-on-color hover:bg-accent-primary-hover disabled:opacity-45"
              >
                {isCreatingTickets ? <Loader2 className="size-3.5 animate-spin" /> : <Ticket className="size-3.5" />}
                Create {uncreatedSelectedCount} Ticket{uncreatedSelectedCount === 1 ? "" : "s"}
              </button>
            </div>

            {/* Action Items Cards */}
            {actionItems.length === 0 ? (
              <p className="text-xs py-8 text-center text-tertiary">
                No action items extracted yet. Click <strong>Add item</strong> or update the transcript and hit{" "}
                <strong>Re-analyze</strong>.
              </p>
            ) : (
              <div className="flex flex-col gap-3">
                {actionItems.map((item) => {
                  const isCreated = Boolean(item.issue_id);
                  const isExpanded = expandedItemId === item.id;
                  const itemProjectId = item.project_id || defaultProjectId;
                  return (
                    <div
                      key={item.id}
                      className={cn(
                        "rounded-xl border p-3.5 transition-colors",
                        isCreated
                          ? "border-success-strong/40 bg-success-subtle/20"
                          : item.selected
                            ? "border-accent-strong/50 bg-surface-1"
                            : "border-subtle bg-surface-2/30 opacity-75"
                      )}
                    >
                      <div className="flex items-start gap-3">
                        {isCreated ? (
                          <span className="mt-0.5 flex size-4 flex-shrink-0 items-center justify-center rounded-full bg-success-primary text-on-color">
                            <Check className="size-3" />
                          </span>
                        ) : (
                          <input
                            type="checkbox"
                            checked={item.selected}
                            onChange={(e) => updateItem(item.id, { selected: e.target.checked })}
                            className="accent-accent-primary mt-1 size-4 flex-shrink-0"
                          />
                        )}

                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            {isCreated ? (
                              <div className="flex items-center gap-2">
                                <a
                                  href={`/${workspaceSlug}/projects/${itemProjectId}/issues/${item.issue_id}`}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-xs inline-flex items-center gap-1 rounded bg-accent-subtle px-2 py-0.5 font-semibold text-accent-primary hover:underline"
                                >
                                  {item.issue_identifier || "Ticket"}
                                  <ExternalLink className="size-3" />
                                </a>
                                <span className="text-xs font-semibold text-primary">{item.title}</span>
                              </div>
                            ) : (
                              <input
                                type="text"
                                value={item.title}
                                onChange={(e) => updateItem(item.id, { title: e.target.value })}
                                placeholder="Ticket title..."
                                className="text-xs min-w-[220px] flex-1 rounded-md border border-transparent bg-transparent px-1.5 py-0.5 font-semibold text-primary hover:border-subtle focus:border-accent-strong focus:bg-surface-1 focus:outline-none"
                              />
                            )}

                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => setExpandedItemId(isExpanded ? null : item.id)}
                                className="rounded px-2 py-0.5 text-[11px] font-medium text-accent-primary hover:bg-accent-subtle"
                              >
                                {isExpanded ? "Hide details" : "Details"}
                              </button>
                              {!isCreated && (
                                <button
                                  type="button"
                                  title="Remove action item"
                                  onClick={() => removeItem(item.id)}
                                  className="rounded p-1 text-tertiary hover:bg-surface-2 hover:text-danger-primary"
                                >
                                  <Trash2 className="size-3.5" />
                                </button>
                              )}
                            </div>
                          </div>

                          {/* Metadata selectors */}
                          <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px]">
                            <select
                              disabled={isCreated}
                              value={item.project_id || defaultProjectId}
                              onChange={(e) => updateItem(item.id, { project_id: e.target.value })}
                              className="h-7 rounded-md border border-subtle bg-surface-1 px-2 text-[11px] text-primary disabled:opacity-70"
                            >
                              <option value="">Project...</option>
                              {meeting.projects.map((p) => (
                                <option key={p.id} value={p.id}>
                                  {p.identifier}
                                </option>
                              ))}
                            </select>

                            <select
                              disabled={isCreated}
                              value={item.priority}
                              onChange={(e) =>
                                updateItem(item.id, {
                                  priority: e.target.value as IMeetingActionItem["priority"],
                                })
                              }
                              className="h-7 rounded-md border border-subtle bg-surface-1 px-2 text-[11px] text-primary capitalize disabled:opacity-70"
                            >
                              <option value="urgent">Urgent</option>
                              <option value="high">High</option>
                              <option value="medium">Medium</option>
                              <option value="low">Low</option>
                              <option value="none">No priority</option>
                            </select>

                            <select
                              disabled={isCreated}
                              value={item.assignee_id || ""}
                              onChange={(e) => {
                                const uid = e.target.value || null;
                                const m = meeting.members.find((mem) => mem.id === uid);
                                updateItem(item.id, {
                                  assignee_id: uid,
                                  assignee_name: m?.display_name || "",
                                });
                              }}
                              className="h-7 max-w-[160px] rounded-md border border-subtle bg-surface-1 px-2 text-[11px] text-primary disabled:opacity-70"
                            >
                              <option value="">
                                {item.assignee_name ? `Unmatched: ${item.assignee_name}` : "Unassigned"}
                              </option>
                              {meeting.members.map((m) => (
                                <option key={m.id} value={m.id}>
                                  {m.display_name}
                                </option>
                              ))}
                            </select>

                            <div className="inline-flex h-7 items-center gap-1 rounded-md border border-subtle bg-surface-1 px-2">
                              <Calendar className="size-3 text-tertiary" />
                              <input
                                type="date"
                                disabled={isCreated}
                                value={item.target_date || ""}
                                onChange={(e) => updateItem(item.id, { target_date: e.target.value || null })}
                                className="bg-transparent text-[11px] text-primary focus:outline-none disabled:opacity-70"
                              />
                            </div>
                          </div>

                          {/* Preview or editable detailed ticket description */}
                          {isExpanded ? (
                            <div className="mt-3 flex flex-col gap-2">
                              <label htmlFor={`desc-${item.id}`} className="text-[11px] font-medium text-secondary">
                                Detailed Ticket Description
                              </label>
                              <textarea
                                id={`desc-${item.id}`}
                                disabled={isCreated}
                                rows={5}
                                defaultValue={stripHtmlPreview(item.description_html)}
                                onBlur={(e) =>
                                  updateItem(item.id, { description_html: plainTextToHtml(e.target.value) })
                                }
                                className="text-xs w-full rounded-lg border border-subtle bg-surface-1 p-2.5 leading-relaxed text-primary focus:border-accent-strong focus:outline-none disabled:opacity-75"
                              />
                              {item.quote && (
                                <p className="rounded-md bg-surface-2/60 px-2.5 py-1.5 text-[11px] text-secondary italic">
                                  Meeting quote: &quot;{item.quote}&quot;
                                </p>
                              )}
                            </div>
                          ) : (
                            <p className="mt-2 line-clamp-2 text-[11px] text-secondary">
                              {stripHtmlPreview(item.description_html)}
                            </p>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>

        {/* Right 4 cols: Full Searchable Timestamped Transcript */}
        <aside className="flex flex-col rounded-xl border border-subtle bg-surface-1 p-4 lg:col-span-4">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-primary">Transcript</h2>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={handleCopyTranscript}
                title="Copy full transcript"
                className="rounded-md p-1.5 text-secondary hover:bg-surface-2 hover:text-primary"
              >
                <Copy className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setEditingTranscript((v) => !v)}
                className="rounded-md px-2 py-1 text-[11px] font-medium text-accent-primary hover:bg-accent-subtle"
              >
                {editingTranscript ? "Done" : "Edit"}
              </button>
            </div>
          </div>

          {editingTranscript ? (
            <div className="flex flex-1 flex-col gap-2">
              <textarea
                rows={18}
                value={transcriptDraft}
                onChange={(e) => setTranscriptDraft(e.target.value)}
                className="text-xs w-full flex-1 rounded-lg border border-subtle bg-surface-1 p-3 leading-relaxed text-primary focus:border-accent-strong focus:outline-none"
              />
              <button
                type="button"
                disabled={isAnalyzing}
                onClick={() => void handleReanalyze()}
                className="text-xs inline-flex h-8 items-center justify-center gap-1.5 rounded-lg bg-accent-primary px-3 font-semibold text-on-color hover:bg-accent-primary-hover disabled:opacity-50"
              >
                {isAnalyzing ? <Loader2 className="size-3.5 animate-spin" /> : <Sparkles className="size-3.5" />}
                Save &amp; Re-analyze Transcript
              </button>
            </div>
          ) : (
            <>
              <div className="relative mb-3">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-tertiary" />
                <input
                  type="text"
                  value={transcriptSearch}
                  onChange={(e) => setTranscriptSearch(e.target.value)}
                  placeholder="Search transcript..."
                  className="text-xs h-8 w-full rounded-md border border-subtle bg-surface-1 pr-3 pl-8 text-primary focus:border-accent-strong focus:outline-none"
                />
              </div>

              <div className="max-h-[680px] flex-1 overflow-y-auto pr-1">
                {filteredSegments.length > 0 ? (
                  <div className="flex flex-col gap-2.5">
                    {filteredSegments.map((seg) => (
                      <div key={`${seg.start}-${seg.text.slice(0, 20)}`} className="text-xs flex gap-2.5">
                        <span className="font-mono mt-0.5 flex-shrink-0 text-[10px] font-medium text-tertiary">
                          {formatTimestamp(seg.start)}
                        </span>
                        <p className="leading-relaxed text-primary">{seg.text}</p>
                      </div>
                    ))}
                  </div>
                ) : meeting.transcript ? (
                  <p className="text-xs leading-relaxed whitespace-pre-wrap text-primary">{meeting.transcript}</p>
                ) : (
                  <p className="text-xs py-10 text-center text-tertiary">
                    No transcript recorded yet. Click <strong>Edit</strong> to paste or dictate a transcript.
                  </p>
                )}
              </div>
            </>
          )}
        </aside>
      </div>
    </div>
  );
});
