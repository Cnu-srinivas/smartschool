import type { CmsMenuItem, CmsMenuOrderEntry } from "./schemas";

/* ----------------------------- datetime-local <-> ISO ----------------------------- */

const pad = (n: number) => String(n).padStart(2, "0");

/** ISO instant → `yyyy-MM-ddTHH:mm` in the browser's timezone (for `<input type="datetime-local">`). */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** `datetime-local` value → ISO instant with offset (null when empty/invalid). */
export function fromLocalInput(value: string): string | null {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

/* ----------------------------------- Menu tree ----------------------------------- */

export type MenuMove = "up" | "down" | "indent" | "outdent";

/** Flatten the tree into the order payload the API expects (parents before their children). */
export function flattenMenu(items: readonly CmsMenuItem[]): CmsMenuOrderEntry[] {
  return items.flatMap((item) => [
    { id: item.id, parent_id: null },
    ...item.children.map((child) => ({ id: child.id, parent_id: item.id })),
  ]);
}

function cloneTree(items: readonly CmsMenuItem[]): CmsMenuItem[] {
  return items.map((item) => ({ ...item, children: [...item.children] }));
}

/** Swap `list[a]` and `list[b]` in place (both indexes must exist). */
function swap<T>(list: T[], a: number, b: number): boolean {
  const first = list[a];
  const second = list[b];
  if (first === undefined || second === undefined) return false;
  list[a] = second;
  list[b] = first;
  return true;
}

/**
 * Apply a button move to the two-level tree; returns null when the move is not possible
 * (first item up, last item down, indenting the first item or an item that has children...).
 */
export function moveMenuItem(
  items: readonly CmsMenuItem[],
  id: number,
  move: MenuMove,
): CmsMenuItem[] | null {
  const tree = cloneTree(items);
  const rootIndex = tree.findIndex((item) => item.id === id);
  const root = tree[rootIndex];
  if (root) {
    if (move === "up" || move === "down") {
      return swap(tree, rootIndex, move === "up" ? rootIndex - 1 : rootIndex + 1) ? tree : null;
    }
    const parent = tree[rootIndex - 1];
    if (move === "indent" && parent && root.children.length === 0) {
      tree.splice(rootIndex, 1);
      parent.children.push({ ...root, parent_id: parent.id });
      return tree;
    }
    return null; // outdent of a top-level item, or indent not possible
  }
  for (const [p, parent] of tree.entries()) {
    const index = parent.children.findIndex((child) => child.id === id);
    const child = parent.children[index];
    if (!child) continue;
    if (move === "up" || move === "down") {
      return swap(parent.children, index, move === "up" ? index - 1 : index + 1) ? tree : null;
    }
    if (move === "outdent") {
      parent.children.splice(index, 1);
      tree.splice(p + 1, 0, { ...child, parent_id: null, children: [] });
      return tree;
    }
    return null; // two levels only
  }
  return null;
}

/** Swap two neighbours in a flat id list (banners, album images). */
export function moveId(ids: readonly number[], id: number, delta: -1 | 1): number[] | null {
  const next = [...ids];
  const index = next.indexOf(id);
  return index >= 0 && swap(next, index, index + delta) ? next : null;
}

/* ------------------------------------- Misc ------------------------------------- */

/** Readable text colour (#000 / #fff) for a hex background. */
export function contrastText(hex: string): string {
  const match = /^#?([0-9a-f]{6})$/i.exec(hex);
  if (!match) return "#ffffff";
  const n = parseInt(match[1] ?? "ffffff", 16);
  const channel = (v: number) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  const luminance =
    0.2126 * channel((n >> 16) & 255) +
    0.7152 * channel((n >> 8) & 255) +
    0.0722 * channel(n & 255);
  // Whichever gives the higher WCAG contrast ratio (black wins above L ≈ 0.179).
  return (luminance + 0.05) / 0.05 > 1.05 / (luminance + 0.05) ? "#000000" : "#ffffff";
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
