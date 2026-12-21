import type { Field } from "../api/schemas";

/** The next field that still needs a person, after `from`, wrapping round; or null. */
export function nextOpen(fields: readonly Field[], from: number): number | null {
  for (let step = 1; step <= fields.length; step++) {
    const index = (from + step) % fields.length;
    if (fields[index]?.status === "needs_review") return index;
  }
  return null;
}

/** Where review should start: the first field that needs a person, else the first field. */
export function firstFocus(fields: readonly Field[]): number {
  const index = fields.findIndex((f) => f.status === "needs_review");
  return index === -1 ? 0 : index;
}

export function clamp(index: number, length: number): number {
  return Math.max(0, Math.min(length - 1, index));
}

/** Whether a key event should be left to a text field or a modifier shortcut. */
export function isTyping(event: KeyboardEvent): boolean {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}
