/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
// services
import { APIService } from "@/services/api.service";
// types
import type {
  IBoardCanvasData,
  IBoardDetail,
  IBoardEdge,
  IBoardLinkedIssue,
  IBoardProjectOption,
  IBoardProjectStateOption,
  IBoardSummary,
  TBoardNode,
} from "@/components/boards/types";

const unwrap = <T>(promise: Promise<{ data?: T } | undefined>): Promise<T> =>
  promise
    .then((response) => response?.data as T)
    .catch((error) => {
      throw error?.response?.data ?? error;
    });

export class BoardService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private url(workspaceSlug: string, rest = "") {
    return `/api/workspaces/${workspaceSlug}/boards/${rest}`;
  }

  listBoards(
    workspaceSlug: string,
    params?: { project_id?: string; search?: string; starred?: boolean }
  ): Promise<IBoardSummary[]> {
    const query: Record<string, string> = {};
    if (params?.project_id) query.project_id = params.project_id;
    if (params?.search) query.search = params.search;
    if (params?.starred) query.starred = "true";
    return unwrap(this.get(this.url(workspaceSlug), { params: query }));
  }

  createBoard(
    workspaceSlug: string,
    payload: {
      name: string;
      description?: string;
      project_id?: string | null;
      icon_color?: string;
      template_key?: string;
      data?: IBoardCanvasData;
      is_public?: boolean;
    }
  ): Promise<IBoardDetail> {
    return unwrap(this.post(this.url(workspaceSlug), payload));
  }

  getBoard(workspaceSlug: string, boardId: string): Promise<IBoardDetail> {
    return unwrap(this.get(this.url(workspaceSlug, `${boardId}/`)));
  }

  updateBoard(
    workspaceSlug: string,
    boardId: string,
    payload: Partial<{
      name: string;
      description: string;
      project_id: string | null;
      icon_color: string;
      is_starred: boolean;
      data: IBoardCanvasData;
      is_public: boolean;
      visibility: "private" | "public";
    }>,
    hydrate = false
  ): Promise<IBoardSummary & Partial<Pick<IBoardDetail, "linked_issues" | "project_states">>> {
    return unwrap(
      this.patch(this.url(workspaceSlug, `${boardId}/`), payload, {
        params: hydrate ? { hydrate: "true" } : undefined,
      })
    );
  }

  deleteBoard(workspaceSlug: string, boardId: string): Promise<void> {
    return unwrap(this.delete(this.url(workspaceSlug, `${boardId}/`)));
  }

  duplicateBoard(workspaceSlug: string, boardId: string): Promise<IBoardSummary> {
    return unwrap(this.post(this.url(workspaceSlug, `${boardId}/duplicate/`), {}));
  }

  searchIssues(
    workspaceSlug: string,
    params?: { q?: string; project_id?: string }
  ): Promise<{ issues: IBoardLinkedIssue[]; projects: IBoardProjectOption[] }> {
    const query: Record<string, string> = {};
    if (params?.q) query.q = params.q;
    if (params?.project_id) query.project_id = params.project_id;
    return unwrap(this.get(this.url(workspaceSlug, "issues/search/"), { params: query }));
  }

  quickCreateIssue(
    workspaceSlug: string,
    payload: {
      project_id: string;
      name: string;
      description_html?: string;
      priority?: string;
      state_id?: string | null;
      assignee_ids?: string[];
    }
  ): Promise<{ issue: IBoardLinkedIssue; states: IBoardProjectStateOption[] }> {
    return unwrap(this.post(this.url(workspaceSlug, "issues/quick-create/"), payload));
  }

  quickUpdateIssue(
    workspaceSlug: string,
    issueId: string,
    payload: Partial<{ state_id: string; priority: string; name: string }>
  ): Promise<IBoardLinkedIssue> {
    return unwrap(this.patch(this.url(workspaceSlug, `issues/${issueId}/`), payload));
  }

  generateArchitecture(
    workspaceSlug: string,
    boardId: string,
    payload: {
      prompt: string;
      direction?: "LR" | "TB";
      replace?: boolean;
      apply?: boolean;
      render_style?: "clean" | "sketch";
    }
  ): Promise<{
    board_id: string;
    model: string;
    applied: boolean;
    title: string;
    direction: "LR" | "TB";
    nodes: TBoardNode[];
    edges: IBoardEdge[];
    eraser_dsl: string;
  }> {
    return unwrap(this.post(this.url(workspaceSlug, `${boardId}/generate-architecture/`), payload));
  }
}

export const boardService = new BoardService();
