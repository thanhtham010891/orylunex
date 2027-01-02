import { timeZoneOptions } from "./orgDate";

/** Zones that browsers still list under an old name, and their name of today. */
const TODAY: Record<string, string> = {
  "Africa/Asmera": "Africa/Asmara",
  "America/Buenos_Aires": "America/Argentina/Buenos_Aires",
  "America/Godthab": "America/Nuuk",
  "America/Indianapolis": "America/Indiana/Indianapolis",
  "America/Louisville": "America/Kentucky/Louisville",
  "Asia/Calcutta": "Asia/Kolkata",
  "Asia/Katmandu": "Asia/Kathmandu",
  "Asia/Rangoon": "Asia/Yangon",
  "Asia/Saigon": "Asia/Ho_Chi_Minh",
  "Atlantic/Faeroe": "Atlantic/Faroe",
  "Europe/Kiev": "Europe/Kyiv",
  "Pacific/Enderbury": "Pacific/Kanton",
  "Pacific/Ponape": "Pacific/Pohnpei",
  "Pacific/Truk": "Pacific/Chuuk",
};

function isKnown(zone: string) {
  try {
    return !!new Intl.DateTimeFormat("en", { timeZone: zone });
  } catch {
    return false;
  }
}

/** The name of today of a zone, if the browser knows it. */
export function zoneToday(zone: string) {
  const today = TODAY[zone];
  return today && isKnown(today) ? today : zone;
}

/** Every zone once, by its name of today where the browser knows that one. `value` keeps the name it has. */
export function zonesWith(value: string) {
  const named = timeZoneOptions(value).map((zone) => (zone === value ? zone : zoneToday(zone)));
  return [...new Set(["UTC", ...named])].sort();
}

/** "Asia/Ho_Chi_Minh" as people write it. */
export const written = (zone: string) => zone.replaceAll("_", " ");
const words = (text: string) => text.toLowerCase().split(/[\s/_]+/);

const oldNames = (zone: string) =>
  Object.keys(TODAY)
    .filter((old) => TODAY[old] === zone)
    .join(" ");

/** Those with every word typed at the start of one of theirs, in any order, the old name too: "minh ho" and "saigon"
 * both find Asia/Ho_Chi_Minh. */
export function matching(zones: string[], typed: string) {
  const wanted = words(typed).filter(Boolean);
  return zones.filter((zone) => {
    const parts = words(`${zone} ${oldNames(zone)}`);
    return wanted.every((word) => parts.some((part) => part.startsWith(word)));
  });
}
