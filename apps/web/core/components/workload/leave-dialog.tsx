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
import type { TLeave } from "./leave-utils";

/** What the dialog opens on: an existing leave, or the person and day to start a new one from. */
export type TLeaveDraft = { leave?: TLeave; memberId: string; date: string };

type Props = {
  workspaceSlug: string;
  draft: TLeaveDraft;
  /** who leave can be added for: everyone for an admin, only yourself otherwise */
  people: { id: string; name: string }[];
  onClose: () => void;
  onSaved: () => unknown;
};

const errorMessage = (error: unknown) => (error as { error?: string } | undefined)?.error;
const field = "rounded-md border border-subtle bg-surface-1 px-2 py-1.5 text-body-sm-regular";

/** Add, change or delete someone's leave. */
export function LeaveDialog({ workspaceSlug, draft, people, onClose, onSaved }: Props) {
  const { leave } = draft;
  const [memberId, setMemberId] = useState(leave?.member_id ?? draft.memberId);
  const [start, setStart] = useState(leave?.start_date ?? draft.date);
  const [end, setEnd] = useState(leave?.end_date ?? draft.date);
  const [note, setNote] = useState(leave?.note ?? "");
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
    const data = { member_id: memberId, start_date: start, end_date: end, note: note.trim() };
    void run(
      () => (leave ? leaveService.update(workspaceSlug, leave.id, data) : leaveService.create(workspaceSlug, data)),
      "Could not save the leave"
    );
  };

  const remove = () => {
    if (!leave || !window.confirm("Delete this leave?")) return;
    void run(() => leaveService.remove(workspaceSlug, leave.id), "Could not delete the leave");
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
          <h3 className="text-h5-medium">{leave ? "Edit leave" : "Add leave"}</h3>
          <button type="button" aria-label="Close" onClick={onClose} className="rounded-sm p-1 hover:bg-layer-1">
            <X className="size-4" />
          </button>
        </div>
        <label className="flex flex-col gap-1 text-caption-md-medium text-secondary">
          Person
          <select
            value={memberId}
            onChange={(event) => setMemberId(event.target.value)}
            disabled={!!leave || people.length < 2}
            className={field}
          >
            {people.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
              </option>
            ))}
          </select>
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
        <label className="flex flex-col gap-1 text-caption-md-medium text-secondary">
          Note (optional, seen by the person and admins)
          <input value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} className={field} />
        </label>
        <div className="flex items-center gap-2">
          {leave && (
            <Button type="button" variant="error-outline" size="sm" onClick={remove} disabled={busy}>
              Delete
            </Button>
          )}
          <span className="ml-auto" />
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="sm" loading={busy} disabled={!memberId || !start || !end}>
            Save
          </Button>
        </div>
      </form>
    </ModalCore>
  );
}
