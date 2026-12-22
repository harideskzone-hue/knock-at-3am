/** Company-local date helpers. The company time zone comes from the server. */
function offsetMs(utcMs: number, tz: string): number {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: tz,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).formatToParts(new Date(utcMs));
  const n = (t: string) => Number(parts.find((p) => p.type === t)?.value);
  const asUtc = Date.UTC(n("year"), n("month") - 1, n("day"), n("hour"), n("minute"), n("second"));
  return asUtc - Math.floor(utcMs / 1000) * 1000;
}

/** UTC ms of a company-local "YYYY-MM-DD" at hh:mm:ss.mmm. */
export function localToUtc(date: string, tz: string, endOfDay = false): number {
  const [y = 1970, m = 1, d = 1] = date.split("-").map(Number);
  const wall = Date.UTC(y, m - 1, d, endOfDay ? 23 : 0, endOfDay ? 59 : 0, endOfDay ? 59 : 0);
  let guess = wall - offsetMs(wall, tz);
  guess = wall - offsetMs(guess, tz);
  return guess + (endOfDay ? 999 : 0);
}

export function localDate(utcMs: number, tz: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(new Date(utcMs));
}

/** "YYYY-MM-DD HH:MM" now, in company time, for the add-a-login form. */
export function nowLocal(tz: string): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: tz,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).formatToParts(new Date());
  const v = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return `${v("year")}-${v("month")}-${v("day")} ${v("hour")}:${v("minute")}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-11-23" (a company date) as "23 Nov 2026", or "23 Nov" without the year. */
export function dayWords(day: string, withYear = true): string {
  const [y = "", m = "1", d = "1"] = day.split("-");
  return `${Number(d)} ${MONTHS[Number(m) - 1]}${withYear ? ` ${y}` : ""}`;
}

/** Two company dates as one range: "23 Nov to 23 Dec 2026", "5 Dec 2025 to 3 Jan 2026". */
export function dayRange(first: string, last: string): string {
  if (first === last) return dayWords(first);
  const sameYear = first.slice(0, 4) === last.slice(0, 4);
  return `${dayWords(first, !sameYear)} to ${dayWords(last)}`;
}

/** Whole numbers the way the server writes them: 6,105. */
export const num = (n: number) => n.toLocaleString("en-US");

/** "1 login", "2 logins". */
export function plural(n: number, word: string, many = `${word}s`): string {
  return `${num(n)} ${n === 1 ? word : many}`;
}

/** UTC ms of a company-local "YYYY-MM-DD HH:MM" (NaN if it is not one). */
export function localTimeToUtc(text: string, tz: string): number {
  const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})$/.exec(text.trim());
  if (!m) return Number.NaN;
  const [y, mo, d, h, mi] = m.slice(1).map(Number) as [number, number, number, number, number];
  const wall = Date.UTC(y, mo - 1, d, h, mi);
  let guess = wall - offsetMs(wall, tz);
  guess = wall - offsetMs(guess, tz);
  return guess;
}
