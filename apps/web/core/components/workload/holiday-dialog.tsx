/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { X } from "lucide-react";
import { Button } from "@plane/propel/button";
import { TOAST_TYPE, setToast } from "@plane/propel/toast";
import { EModalPosition, EModalWidth, ModalCore } from "@plane/ui";
// services
import { leaveService } from "@/services/leave.service";
// local
import type { THoliday } from "./leave-utils";

export type THolidayDraft = { holiday?: THoliday; date: string };

type Props = {
  workspaceSlug: string;
  draft: THolidayDraft;
  onClose: () => void;
  onSaved: () => unknown;
};

const errorMessage = (error: unknown) => (error as { error?: string } | undefined)?.error;
const field = "rounded-md border border-subtle bg-surface-1 px-2 py-1.5 text-body-sm-regular";

/** Add, change or delete a holiday for the whole team (admins). */
export function HolidayDialog({ workspaceSlug, draft, onClose, onSaved }: Props) {
  const { holiday } = draft;
  const [name, setName] = useState(holiday?.name ?? "");
  const [start, setStart] = useState(holiday?.start_date ?? draft.date);
  const [end, setEnd] = useState(holiday?.end_date ?? draft.date);
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<unknown>, failure: string) => {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      setToast({ type: TOAST_TYPE.ERROR, title: failure, message: errorMessage(error) });
      setBusy(false);
      return;
    }
    await onSaved();
    onClose();
  };

  const save = () => {
    const data = { name: name.trim(), start_date: start, end_date: end };
    void run(
      () =>
        holiday
          ? leaveService.updateHoliday(workspaceSlug, holiday.id, data)
          : leaveService.createHoliday(workspaceSlug, data),
      "Could not save the holiday"
    );
  };

  const remove = () => {
    if (!holiday || !window.confirm(`Delete the holiday ${holiday.name}?`)) return;
    void run(() => leaveService.removeHoliday(workspaceSlug, holiday.id), "Could not delete the holiday");
  };

  return (
    <ModalCore isOpen handleClose={onClose} position={EModalPosition.CENTER} width={EModalWidth.MD}>
      <form
        className="flex flex-col gap-3 p-5"
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
      >
        <div className="flex items-center justify-between">
          <h3 className="text-h5-medium">{holiday ? "Edit holiday" : "Add holiday"}</h3>
          <button type="button" aria-label="Close" onClick={onClose} className="rounded-sm p-1 hover:bg-layer-1">
            <X className="size-4" />
          </button>
        </div>
        <p className="text-caption-md-regular text-tertiary">A day off for the whole team.</p>
        <label className="flex flex-col gap-1 text-caption-md-medium text-secondary">
          Name
          <input
            required
            value={name}
            maxLength={100}
            onChange={(event) => setName(event.target.value)}
            className={field}
          />
        </label>
        <div className="flex gap-2">
          <label className="flex min-w-0 flex-1 flex-col gap-1 text-caption-md-medium text-secondary">
            First day
            <input
              type="date"
              required
              value={start}
              onChange={(event) => {
                setStart(event.target.value);
                if (event.target.value > end) setEnd(event.target.value);
              }}
              className={field}
            />
          </label>
          <label className="flex min-w-0 flex-1 flex-col gap-1 text-caption-md-medium text-secondary">
            Last day
            <input
              type="date"
              required
              min={start}
              value={end}
              onChange={(event) => setEnd(event.target.value)}
              className={field}
            />
          </label>
        </div>
        <div className="flex items-center gap-2">
          {holiday && (
            <Button type="button" variant="error-outline" size="sm" onClick={remove} disabled={busy}>
              Delete
            </Button>
          )}
          <span className="ml-auto" />
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="sm" loading={busy} disabled={!name.trim() || !start || !end}>
            Save
          </Button>
        </div>
      </form>
    </ModalCore>
  );
}
