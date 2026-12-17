/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
// services
import { APIService } from "@/services/api.service";
// types
import type { IBoardProjectOption } from "@/components/boards/types";
import type {
  IMeetingActionItem,
  IMeetingCapabilities,
  IMeetingDetail,
  IMeetingSummary,
  ITranscriptSegment,
} from "@/components/meetings/types";

const unwrap = <T>(promise: Promise<{ data?: T } | undefined>): Promise<T> =>
  promise
    .then((response) => response?.data as T)
    .catch((error) => {
      throw error?.response?.data ?? error;
    });

export class MeetingService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private url(workspaceSlug: string, rest = "") {
    return `/api/workspaces/${workspaceSlug}/meetings/${rest}`;
  }

  listMeetings(
    workspaceSlug: string,
    params?: { project_id?: string; board_id?: string; search?: string; visibility?: "private" | "public" }
  ): Promise<{
    meetings: IMeetingSummary[];
    capabilities: IMeetingCapabilities;
    projects: IBoardProjectOption[];
  }> {
    const query: Record<string, string> = {};
    if (params?.project_id) query.project_id = params.project_id;
    if (params?.board_id) query.board_id = params.board_id;
    if (params?.search) query.search = params.search;
    if (params?.visibility) query.visibility = params.visibility;
    return unwrap(this.get(this.url(workspaceSlug), { params: query }));
  }

  createMeeting(
    workspaceSlug: string,
    payload: {
      title?: string;
      project_id?: string | null;
      board_id?: string | null;
      auto_create_tickets?: boolean;
      is_public?: boolean;
      attendees?: string[];
      transcript?: string;
      analyze_now?: boolean;
    }
  ): Promise<IMeetingDetail> {
    return unwrap(this.post(this.url(workspaceSlug), payload));
  }

  getMeeting(workspaceSlug: string, meetingId: string): Promise<IMeetingDetail> {
    return unwrap(this.get(this.url(workspaceSlug, `${meetingId}/`)));
  }

  updateMeeting(
    workspaceSlug: string,
    meetingId: string,
    payload: Partial<{
      title: string;
      project_id: string | null;
      board_id: string | null;
      transcript: string;
      summary: string;
      action_items: IMeetingActionItem[];
      auto_create_tickets: boolean;
      is_public: boolean;
      duration_seconds: number;
    }>
  ): Promise<IMeetingDetail> {
    return unwrap(this.patch(this.url(workspaceSlug, `${meetingId}/`), payload));
  }

  deleteMeeting(workspaceSlug: string, meetingId: string): Promise<void> {
    return unwrap(this.delete(this.url(workspaceSlug, `${meetingId}/`)));
  }

  transcribeChunk(
    workspaceSlug: string,
    meetingId: string,
    audioBlob: Blob,
    filename: string,
    offsetSeconds = 0
  ): Promise<{
    transcribed: boolean;
    whisper_available: boolean;
    chunk_text?: string;
    segments?: ITranscriptSegment[];
    transcript?: string;
    message?: string;
  }> {
    const form = new FormData();
    form.append("audio", audioBlob, filename);
    form.append("offset_seconds", String(offsetSeconds));
    return unwrap(
      this.post(this.url(workspaceSlug, `${meetingId}/transcribe-chunk/`), form, {
        headers: { "Content-Type": "multipart/form-data" },
      })
    );
  }

  finalizeMeeting(
    workspaceSlug: string,
    meetingId: string,
    payload: {
      transcript?: string;
      segments?: ITranscriptSegment[];
      transcription_provider?: string;
      replace_transcript?: boolean;
      duration_seconds?: number;
      project_id?: string | null;
      auto_create_tickets?: boolean;
      audioBlob?: Blob | null;
      audioFilename?: string;
    }
  ): Promise<IMeetingDetail> {
    if (payload.audioBlob) {
      const form = new FormData();
      form.append("audio", payload.audioBlob, payload.audioFilename || "meeting.webm");
      if (payload.transcript) form.append("transcript", payload.transcript);
      if (payload.transcription_provider) form.append("transcription_provider", payload.transcription_provider);
      if (payload.duration_seconds !== undefined) form.append("duration_seconds", String(payload.duration_seconds));
      if (payload.project_id) form.append("project_id", payload.project_id);
      if (payload.auto_create_tickets !== undefined) {
        form.append("auto_create_tickets", payload.auto_create_tickets ? "true" : "false");
      }
      if (payload.replace_transcript) form.append("replace_transcript", "true");
      return unwrap(
        this.post(this.url(workspaceSlug, `${meetingId}/finalize/`), form, {
          headers: { "Content-Type": "multipart/form-data" },
        })
      );
    }
    return unwrap(this.post(this.url(workspaceSlug, `${meetingId}/finalize/`), payload));
  }

  createTickets(
    workspaceSlug: string,
    meetingId: string,
    payload: {
      item_ids?: string[];
      project_id?: string | null;
      board_id?: string | null | false;
      action_items?: IMeetingActionItem[];
    }
  ): Promise<IMeetingDetail> {
    return unwrap(this.post(this.url(workspaceSlug, `${meetingId}/create-tickets/`), payload));
  }
}

export const meetingService = new MeetingService();
