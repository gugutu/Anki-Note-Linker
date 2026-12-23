import { processNoteContent } from "./content";
import type { GraphConnection } from "./types";

export function prepareEdgeTitles(links: GraphConnection[]): void {
  for (const link of links) {
    if (link.title !== undefined) {
      const plain = /[<&]|\[sound:|:oi=1/.test(link.title)
        ? processNoteContent(link.title, false, `${window.location.origin}/`).text
        : link.title;
      const title = plain.replace(/\s+/g, " ").trim();
      if (title) link.title = title;
      else delete link.title;
    }
  }
}

export interface EdgeTitleLayout {
  x: number;
  y: number;
  angle: number;
  width: number;
  fontSize: number;
}

export function edgeTitleLayout(
  sx: number, sy: number, tx: number, ty: number,
  sourceRadius: number, targetRadius: number, scale: number, nodeFontSize: number,
): EdgeTitleLayout | undefined {
  if (!Number.isFinite(scale) || scale < 0.5) return undefined;
  const dx = tx - sx;
  const dy = ty - sy;
  const distance = Math.hypot(dx, dy);
  const available = distance - sourceRadius - targetRadius - 8 / scale;
  if (!Number.isFinite(available) || available * scale < 24) return undefined;
  const fontSize = nodeFontSize * 0.9;
  const offset = 4 / scale + fontSize * 0.7;
  const center = (distance + sourceRadius - targetRadius) / 2;
  const ux = dx / distance;
  const uy = dy / distance;
  let angle = Math.atan2(dy, dx);
  if (angle > Math.PI / 2) angle -= Math.PI;
  else if (angle < -Math.PI / 2) angle += Math.PI;
  // Keep the normal tied to the directed edge, so reciprocal titles use opposite sides.
  return {
    x: sx + ux * center + uy * offset,
    y: sy + uy * center - ux * offset,
    angle,
    width: Math.min(available, 180),
    fontSize,
  };
}
