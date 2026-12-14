/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
// services
import { APIService } from "@/services/api.service";
// types
import type { THoliday, THolidayInput, TLeave, TLeaveInput } from "@/components/workload/leave-utils";

const fail = (error: { response?: { data?: unknown } }) => {
  throw error?.response?.data;
};

/** Team leave (fork feature). */
export class LeaveService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  list(workspaceSlug: string): Promise<TLeave[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/leaves/`)
      .then((response) => response?.data as TLeave[])
      .catch(fail);
  }

  create(workspaceSlug: string, data: TLeaveInput): Promise<TLeave> {
    return this.post(`/api/workspaces/${workspaceSlug}/leaves/`, data)
      .then((response) => response?.data as TLeave)
      .catch(fail);
  }

  update(workspaceSlug: string, leaveId: string, data: Partial<TLeaveInput>): Promise<TLeave> {
    return this.patch(`/api/workspaces/${workspaceSlug}/leaves/${leaveId}/`, data)
      .then((response) => response?.data as TLeave)
      .catch(fail);
  }

  remove(workspaceSlug: string, leaveId: string): Promise<void> {
    return this.delete(`/api/workspaces/${workspaceSlug}/leaves/${leaveId}/`)
      .then(() => undefined)
      .catch(fail);
  }

  listHolidays(workspaceSlug: string): Promise<THoliday[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/holidays/`)
      .then((response) => response?.data as THoliday[])
      .catch(fail);
  }

  createHoliday(workspaceSlug: string, data: THolidayInput): Promise<THoliday> {
    return this.post(`/api/workspaces/${workspaceSlug}/holidays/`, data)
      .then((response) => response?.data as THoliday)
      .catch(fail);
  }

  updateHoliday(workspaceSlug: string, holidayId: string, data: THolidayInput): Promise<THoliday> {
    return this.patch(`/api/workspaces/${workspaceSlug}/holidays/${holidayId}/`, data)
      .then((response) => response?.data as THoliday)
      .catch(fail);
  }

  removeHoliday(workspaceSlug: string, holidayId: string): Promise<void> {
    return this.delete(`/api/workspaces/${workspaceSlug}/holidays/${holidayId}/`)
      .then(() => undefined)
      .catch(fail);
  }
}

export const leaveService = new LeaveService();
