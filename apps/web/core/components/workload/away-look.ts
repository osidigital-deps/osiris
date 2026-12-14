/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** How leave and holidays are drawn: three looks, the viewer picks one. */

import type { CSSProperties } from "react";
import type { TAway } from "./leave-utils";

export type TAwayLook = "badges" | "bars" | "stripes";

export const AWAY_LOOKS: { key: TAwayLook; label: string }[] = [
  { key: "badges", label: "Away: L and H" },
  { key: "bars", label: "Away: bars" },
  { key: "stripes", label: "Away: stripes" },
];

/** Orange for leave, purple for holidays; white text reads on both, in light and dark. */
export const AWAY_COLORS: Record<TAway["kind"], string> = { leave: "#c2570c", holiday: "#7443c6" };
export const AWAY_LETTERS: Record<TAway["kind"], string> = { leave: "L", holiday: "H" };

/** The fill of a day away. Stripes lean opposite ways, so the two differ without colour. */
export const awayStyle = (kind: TAway["kind"], look: TAwayLook): CSSProperties => {
  const color = AWAY_COLORS[kind];
  if (look !== "stripes") return { backgroundColor: color, color: "#ffffff" };
  const angle = kind === "leave" ? 45 : -45;
  return { backgroundImage: `repeating-linear-gradient(${angle}deg, ${color} 0 3px, transparent 3px 7px)` };
};

const LOOK_KEY = "workload_away_look";

export const readLook = (): TAwayLook => {
  try {
    const saved = window.localStorage.getItem(LOOK_KEY);
    return saved === "bars" || saved === "stripes" ? saved : "badges";
  } catch {
    return "badges";
  }
};

export const saveLook = (look: TAwayLook) => {
  try {
    window.localStorage.setItem(LOOK_KEY, look);
  } catch {
    // private window: the choice just isn't remembered
  }
};
