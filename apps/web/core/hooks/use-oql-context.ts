/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import type { TCustomProperty } from "@plane/types";
// hooks
import { useCycle } from "@/hooks/store/use-cycle";
import { useLabel } from "@/hooks/store/use-label";
import { useMember } from "@/hooks/store/use-member";
import { useModule } from "@/hooks/store/use-module";
import { useProject } from "@/hooks/store/use-project";
import { useProjectState } from "@/hooks/store/use-project-state";
import { useRouterParams } from "@/hooks/store/use-router-params";
import { useUser } from "@/hooks/store/user";
import { useProjectIssueTypes } from "@/hooks/use-project-issue-types";
// oql
import type { TOqlContext, TOqlCustomProperty, TOqlEntityOption } from "@/lib/oql/oql";
import { buildOqlMemberOptions } from "@/lib/oql/oql";
// services
import { customPropertyService } from "@/services/issue/custom_property.service";

type TUseOqlContextParams = {
  workspaceSlug?: string;
  projectId?: string;
};

type TNamedEntity = { id?: string; name?: string } | null | undefined;
type TStateLike = { id?: string; name?: string; group?: string } | null | undefined;
type TProjectLike = { id?: string; name?: string; identifier?: string } | null | undefined;

function dedupeEntityOptions(items: TOqlEntityOption[]): TOqlEntityOption[] {
  const seen = new Set<string>();
  const out: TOqlEntityOption[] = [];
  for (const item of items) {
    const key = item.label.trim().toLowerCase();
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push(item);
  }
  return out;
}

function resolveScopedMemberIds(
  projectMemberIds: string[] | null,
  workspaceMemberIds: string[] | null
): string[] | null {
  if (projectMemberIds && projectMemberIds.length > 0) return projectMemberIds;
  if (workspaceMemberIds && workspaceMemberIds.length > 0) return workspaceMemberIds;
  return null;
}

function buildOqlStateOptions(
  rawStates: TStateLike[] | null | undefined,
  isProjectScoped: boolean
): TOqlEntityOption[] {
  const mapped: TOqlEntityOption[] = [];
  for (const state of rawStates ?? []) {
    if (state?.id && state?.name) {
      mapped.push({ id: state.id, label: state.name, subtitle: state.group });
    }
  }
  return isProjectScoped ? mapped : dedupeEntityOptions(mapped);
}

function buildOqlNamedOptions(
  rawItems: TNamedEntity[] | null | undefined,
  isProjectScoped: boolean
): TOqlEntityOption[] {
  const mapped: TOqlEntityOption[] = [];
  for (const item of rawItems ?? []) {
    if (item?.id && item?.name) {
      mapped.push({ id: item.id, label: item.name });
    }
  }
  return isProjectScoped ? mapped : dedupeEntityOptions(mapped);
}

function buildOqlProjectOptions(projectMap: Record<string, TProjectLike> | undefined): TOqlEntityOption[] {
  const out: TOqlEntityOption[] = [];
  for (const proj of Object.values(projectMap ?? {})) {
    if (proj?.id && proj?.name) {
      out.push({ id: proj.id, label: proj.name, subtitle: proj.identifier });
    }
  }
  return out;
}

function buildOqlCustomProperties(raw: TCustomProperty[] | undefined): TOqlCustomProperty[] {
  const out: TOqlCustomProperty[] = [];
  for (const prop of raw ?? []) {
    if (!prop.is_active) continue;
    out.push({
      name: prop.name,
      propertyType: prop.property_type,
      options: prop.options?.filter((o) => o.is_active).map((o) => o.name),
    });
  }
  return out;
}

export function useOqlContext(params?: TUseOqlContextParams): TOqlContext {
  const router = useRouterParams();
  const workspaceSlug = params?.workspaceSlug ?? router.workspaceSlug;
  const projectId = params?.projectId ?? router.projectId;

  const { data: currentUser } = useUser();
  const {
    memberMap,
    project: { getProjectMemberIds },
    workspace: { getWorkspaceMemberIds },
  } = useMember();
  const { getProjectById, projectMap } = useProject();
  const { getProjectStates, stateMap } = useProjectState();
  const { getProjectLabels, workspaceLabels, labelMap } = useLabel();
  const { getProjectCycleIds, getCycleById, cycleMap } = useCycle() as {
    getProjectCycleIds?: (id: string) => string[] | null;
    getCycleById: (
      id: string
    ) => { id: string; name: string; start_date?: string | null; end_date?: string | null } | null;
    cycleMap: Record<string, { id: string; name: string; start_date?: string | null; end_date?: string | null }>;
  };
  const { getProjectModuleDetails, moduleMap } = useModule();

  const project = projectId ? getProjectById(projectId) : undefined;
  const { issueTypes } = useProjectIssueTypes(
    workspaceSlug,
    projectId,
    Boolean(workspaceSlug && projectId && project?.is_issue_type_enabled)
  );

  const { data: customPropsRaw } = useSWR<TCustomProperty[]>(
    workspaceSlug && projectId ? `OQL_CUSTOM_PROPERTIES_${workspaceSlug}_${projectId}` : null,
    () => customPropertyService.list(workspaceSlug as string, projectId as string),
    { revalidateOnFocus: false }
  );

  const scopedMemberIds = resolveScopedMemberIds(
    projectId ? getProjectMemberIds(projectId, false) : null,
    !projectId && workspaceSlug ? getWorkspaceMemberIds(workspaceSlug) : null
  );

  const isProjectScoped = Boolean(projectId);
  const rawStates = projectId ? getProjectStates(projectId) : Object.values(stateMap ?? {});
  const rawLabels = projectId
    ? (getProjectLabels(projectId) ?? Object.values(labelMap ?? {}))
    : (workspaceLabels ?? Object.values(labelMap ?? {}));
  const rawCycles =
    projectId && typeof getProjectCycleIds === "function"
      ? (getProjectCycleIds(projectId) ?? []).map((id) => getCycleById(id))
      : Object.values(cycleMap ?? {});
  const rawModules = projectId ? getProjectModuleDetails(projectId) : Object.values(moduleMap ?? {});

  return {
    currentUserId: currentUser?.id,
    members: buildOqlMemberOptions(memberMap, scopedMemberIds),
    states: buildOqlStateOptions(rawStates, isProjectScoped),
    labels: buildOqlNamedOptions(rawLabels, isProjectScoped),
    sprints: buildOqlNamedOptions(rawCycles, isProjectScoped),
    epics: buildOqlNamedOptions(rawModules, isProjectScoped),
    projects: buildOqlProjectOptions(projectMap),
    issueTypes: buildOqlNamedOptions(issueTypes, true),
    customProperties: buildOqlCustomProperties(customPropsRaw),
  };
}
