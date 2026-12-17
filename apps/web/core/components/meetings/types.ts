/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { IBoardLinkedIssue, IBoardProjectOption } from "@/components/boards/types";

export type TMeetingStatus = "recording" | "processing" | "completed" | "failed";
export type TMeetingVisibility = "private" | "public";

export interface ITranscriptSegment {
  start: number;
  end: number;
  text: string;
  speaker?: string;
}

export interface IMeetingTopic {
  title: string;
  points: string[];
}

export interface IMeetingActionItem {
  id: string;
  title: string;
  description_html: string;
  priority: "urgent" | "high" | "medium" | "low" | "none";
  assignee_id: string | null;
  assignee_name: string;
  target_date: string | null;
  quote: string;
  selected: boolean;
  project_id: string | null;
  state_id?: string | null;
  issue_id: string | null;
  issue_identifier: string | null;
}

export interface IMeetingMemberOption {
  id: string;
  display_name: string;
  full_name: string;
  first_name: string;
  email: string;
}

export interface IMeetingCapabilities {
  whisper_available: boolean;
  ai_summary_available: boolean;
}

export interface IMeetingSummary {
  id: string;
  title: string;
  status: TMeetingStatus;
  is_public: boolean;
  visibility: TMeetingVisibility;
  is_owner: boolean;
  created_by_id: string | null;
  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number;
  project_id: string | null;
  project_name: string | null;
  project_identifier: string | null;
  board_id: string | null;
  board_name: string | null;
  transcription_provider: string;
  summary: string;
  summary_model: string;
  auto_create_tickets: boolean;
  action_item_count: number;
  created_ticket_count: number;
  created_at: string | null;
  updated_at: string | null;
  created_by_name: string | null;
}

export interface IMeetingDetail extends IMeetingSummary {
  can_change_visibility: boolean;
  transcript: string;
  transcript_segments: ITranscriptSegment[];
  key_decisions: string[];
  topics: IMeetingTopic[];
  action_items: IMeetingActionItem[];
  attendees: string[];
  capabilities: IMeetingCapabilities;
  projects: IBoardProjectOption[];
  members: IMeetingMemberOption[];
  auto_created_issues?: IBoardLinkedIssue[];
  created_issues?: IBoardLinkedIssue[];
  board_placed_count?: number;
  errors?: string[];
}
