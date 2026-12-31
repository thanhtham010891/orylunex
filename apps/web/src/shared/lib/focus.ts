/** For what opens in the place of the button that asked for it: the focus goes on from there. */
export const focusOnce = (box: HTMLElement | null) => box?.focus({ preventScroll: true });

/** For what takes the place of the button that had the focus; not when the person went on to something else. */
export const focusIfLost = (box: HTMLElement | null) => {
  if (!document.activeElement || document.activeElement === document.body) focusOnce(box);
};
