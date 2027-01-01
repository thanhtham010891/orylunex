import { formatDateTime, formatTime } from "./format";
import { browserTimeZone, dateIn } from "./orgDate";

/** When something happened, for a list of such things: the time alone when that was today. */
export function formatWhen(iso: string): string {
  const zone = browserTimeZone();
  return dateIn(zone, new Date(iso)) === dateIn(zone) ? formatTime(iso) : formatDateTime(iso);
}
