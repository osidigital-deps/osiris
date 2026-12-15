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

  const projectMemberIds = projectId ? getProjectMemberIds(projectId, false) : null;
  const workspaceMemberIds = !projectId && workspaceSlug ? getWorkspaceMemberIds(workspaceSlug) : null;
  const scopedMemberIds =
    projectMemberIds && projectMemberIds.length > 0
      ? projectMemberIds
      : workspaceMemberIds && workspaceMemberIds.length > 0
        ? workspaceMemberIds
        : null;
  const members: TOqlEntityOption[] = buildOqlMemberOptions(memberMap, scopedMemberIds);

  const rawStates = projectId ? getProjectStates(projectId) : Object.values(stateMap ?? {});
  const mappedStates: TOqlEntityOption[] = (rawStates ?? [])
    .filter((s) => Boolean(s?.id && s?.name))
    .map((s) => ({
      id: s.id,
      label: s.name,
      subtitle: s.group,
    }));
  const states = projectId ? mappedStates : dedupeEntityOptions(mappedStates);

  const rawLabels = projectId
    ? (getProjectLabels(projectId) ?? Object.values(labelMap ?? {}))
    : (workspaceLabels ?? Object.values(labelMap ?? {}));
  const mappedLabels: TOqlEntityOption[] = rawLabels
    .filter((l) => Boolean(l?.id && l?.name))
    .map((l) => ({
      id: l.id,
      label: l.name,
    }));
  const labels = projectId ? mappedLabels : dedupeEntityOptions(mappedLabels);

  const cycleSource =
    projectId && typeof getProjectCycleIds === "function"
      ? (getProjectCycleIds(projectId) ?? [])
          .map((id) => getCycleById(id))
          .filter((c): c is NonNullable<typeof c> => Boolean(c))
      : Object.values(cycleMap ?? {});
  const mappedSprints: TOqlEntityOption[] = cycleSource
    .filter((c) => Boolean(c?.id && c?.name))
    .map((c) => ({
      id: c.id,
      label: c.name,
    }));
  const sprints = projectId ? mappedSprints : dedupeEntityOptions(mappedSprints);

  const rawModules = projectId ? getProjectModuleDetails(projectId) : Object.values(moduleMap ?? {});
  const mappedEpics: TOqlEntityOption[] = (rawModules ?? [])
    .filter((m) => Boolean(m?.id && m?.name))
    .map((m) => ({
      id: m.id,
      label: m.name,
    }));
  const epics = projectId ? mappedEpics : dedupeEntityOptions(mappedEpics);

  const projects: TOqlEntityOption[] = Object.values(projectMap ?? {})
    .filter((p) => Boolean(p?.id && p?.name))
    .map((p) => ({
      id: p.id,
      label: p.name,
      subtitle: p.identifier,
    }));

  const mappedIssueTypes: TOqlEntityOption[] = issueTypes.map((t) => ({
    id: t.id,
    label: t.name,
  }));

  const customProperties: TOqlCustomProperty[] = (customPropsRaw ?? [])
    .filter((p) => p.is_active)
    .map((p) => ({
      name: p.name,
      propertyType: p.property_type,
      options: p.options?.filter((o) => o.is_active).map((o) => o.name),
    }));

  return {
    currentUserId: currentUser?.id,
    members,
    states,
    labels,
    sprints,
    epics,
    projects,
    issueTypes: mappedIssueTypes,
    customProperties,
  };
}
