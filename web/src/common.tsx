import type { Level } from "./api";
import { isNew } from "./live";

// Level is always written as a word; colour (High only) is extra, never the only signal.
export function LevelTag({ level }: { level: Level }) {
  return (
    <span className={`level level-${level.toLowerCase()}`} data-testid="level">
      {level === "High" && <span aria-hidden="true">▲ </span>}
      {level}
    </span>
  );
}

export function NewMark({ id }: { id: number }) {
  return isNew(id) ? (
    <span className="new" data-testid="new-mark">
      New
    </span>
  ) : null;
}

export function Loading({ what }: { what: string }) {
  return (
    <p className="state" role="status">
      Loading {what}…
    </p>
  );
}

export function Problem({
  message,
  busy,
  retry,
}: {
  message: string;
  busy?: boolean;
  retry?: () => void;
}) {
  return (
    <div className={busy ? "problem busy" : "problem"} role="alert" data-testid="problem">
      <p>
        {busy ? "Busy: " : "Problem: "}
        {message}
      </p>
      {retry && (
        <button type="button" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export const RULE_WORDS: Record<string, string> = {
  BURST: "Burst of failed logins",
  TWO_CITY: "Two far-apart cities",
  NIGHT: "Night login",
};
