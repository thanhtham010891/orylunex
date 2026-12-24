/** Whether a key press belongs to the element that has the focus: text being typed, or a choice in a menu. Single-key
 * shortcuts leave those alone. */
export function takesKeys(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target instanceof HTMLInputElement) return !["checkbox", "radio", "button"].includes(target.type);
  return target.isContentEditable || target.matches("textarea, select");
}
