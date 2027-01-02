/** For what opens in the place of the button that asked for it: the focus goes on from there. */
export const focusOnce = (box: HTMLElement | null) => box?.focus({ preventScroll: true });

/** For what takes the place of the button that had the focus; not when the person went on to something else. Safari gives
 * a button that is pressed no focus, but what is around it, such as the whole page. */
export const focusIfLost = (box: HTMLElement | null) => {
  const at = document.activeElement;
  // What is around it has the focus too while its text is being selected.
  const selecting = at !== document.body && document.getSelection()?.isCollapsed === false;
  if (!at || (at.contains(box) && !selecting)) focusOnce(box);
};
