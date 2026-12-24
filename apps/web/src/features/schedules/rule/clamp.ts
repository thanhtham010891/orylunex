/** The whole number typed in a field, kept within min..max; a fraction is rounded, anything not a number becomes min. */
export const clamp = (value: string, max: number, min = 1) =>
  Math.max(min, Math.min(max, Math.round(Number(value)) || min));
