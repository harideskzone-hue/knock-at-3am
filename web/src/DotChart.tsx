import { useEffect, useMemo, useRef, useState } from "react";
import type { Dot } from "./api";
import { alertHref } from "./route";
import { localDate } from "./time";

const LEFT = 52;
const RIGHT = 8;
const TOP = 10;
const BOTTOM = 34;

/* The chart is drawn at the width it is shown at, so its text stays readable on a phone. */
type Geom = { W: number; H: number; PLOT_W: number; PLOT_H: number };
function geom(width: number): Geom {
  const W = Math.max(300, Math.min(1400, Math.round(width)));
  const H = W < 600 ? 300 : 330;
  return { W, H, PLOT_W: W - LEFT - RIGHT, PLOT_H: H - TOP - BOTTOM };
}
export const CANVAS_OVER = 1500; // more dots than this are drawn on a canvas

const ACCENT = "#b3261e"; // the one strong colour: High only
const INK = "#1f1f1f";
const QUIET = "#6e6e6e";

function colour(d: Dot): string {
  if (d.level === "High") return ACCENT;
  if (d.alert_id !== null) return INK;
  return QUIET;
}

type Placed = { d: Dot; x: number; y: number; r: number };

function days(from: number, to: number, tz: string): string[] {
  const out: string[] = [];
  for (let t = from + 1; t <= to + 86_400_000; t += 86_400_000) {
    const day = localDate(Math.min(t, to), tz);
    if (!out.includes(day)) out.push(day);
  }
  return out.slice(-31);
}

const yOf = (g: Geom, minute: number) => TOP + (1 - minute / 1440) * g.PLOT_H;

function path(p: Placed): string {
  const { x, y: cy, r } = p;
  switch (p.d.kind) {
    case "success":
      return `M ${x + r} ${cy} A ${r} ${r} 0 1 0 ${x - r} ${cy} A ${r} ${r} 0 1 0 ${x + r} ${cy}`;
    case "failure":
      return `M ${x - r} ${cy - r} L ${x + r} ${cy + r} M ${x - r} ${cy + r} L ${x + r} ${cy - r}`;
    case "alert_success": // diamond
      return `M ${x} ${cy - r - 1} L ${x + r + 1} ${cy} L ${x} ${cy + r + 1} L ${x - r - 1} ${cy} Z`;
    default: // alert_failure: triangle
      return `M ${x} ${cy - r - 1} L ${x + r + 1} ${cy + r} L ${x - r - 1} ${cy + r} Z`;
  }
}

const filled = (d: Dot) => d.kind === "alert_success" || d.kind === "alert_failure";

function Axes({ dayList, g }: { dayList: string[]; g: Geom }) {
  const { W, H, PLOT_W } = g;
  const y = (m: number) => yOf(g, m);
  const col = PLOT_W / Math.max(1, dayList.length);
  const step = Math.max(1, Math.ceil(dayList.length / (W < 600 ? 5 : 10)));
  return (
    <g>
      <rect x={LEFT} y={y(240)} width={PLOT_W} height={y(60) - y(240)} className="night-band" />
      <text x={LEFT - 6} y={y(150) + 4} textAnchor="end" className="night-label">
        1–4
      </text>
      {[0, 6, 12, 18, 24].map((h) => (
        <g key={h}>
          <line x1={LEFT} x2={W - RIGHT} y1={y(h * 60)} y2={y(h * 60)} className="grid" />
          <text x={LEFT - 6} y={y(h * 60) + 4} textAnchor="end" className="tick">
            {String(h).padStart(2, "0")}:00
          </text>
        </g>
      ))}
      {dayList.map((d, i) =>
        i % step === 0 ? (
          <text
            key={d}
            x={LEFT + (i + 0.5) * col}
            y={H - BOTTOM + 16}
            textAnchor="middle"
            className="tick"
          >
            {d.slice(5)}
          </text>
        ) : null,
      )}
      <text x={LEFT + PLOT_W / 2} y={H - 4} textAnchor="middle" className="tick">
        Day (company time)
      </text>
    </g>
  );
}

export function DotChart({
  dots,
  from,
  to,
  tz,
  onOpen,
}: {
  dots: Dot[];
  from: number;
  to: number;
  tz: string;
  onOpen: (id: number) => void;
}) {
  const dayList = useMemo(() => days(from, to, tz), [from, to, tz]);
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(900);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setWidth(el.clientWidth || 900);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const g = useMemo(() => geom(width), [width]);
  const { W, H } = g;
  const placed = useMemo<Placed[]>(() => {
    const col = g.PLOT_W / Math.max(1, dayList.length);
    const index = new Map(dayList.map((d, i) => [d, i]));
    const out = dots.map((d) => ({
      d,
      x: LEFT + ((index.get(d.day) ?? 0) + 0.5) * col,
      y: yOf(g, d.minute),
      r: Math.min(6, 2.2 + Math.log2(d.count)),
    }));
    // alert records on top
    return out.sort((a, b) => Number(a.d.alert_id !== null) - Number(b.d.alert_id !== null));
  }, [dots, dayList, g]);
  const onCanvas = dots.length > CANVAS_OVER;

  const pick = (px: number, py: number) => {
    let best: Placed | null = null;
    let dist = 64;
    for (const p of placed) {
      if (p.d.alert_id === null) continue;
      const dd = (p.x - px) ** 2 + (p.y - py) ** 2;
      if (dd <= dist) {
        dist = dd;
        best = p;
      }
    }
    if (best?.d.alert_id) onOpen(best.d.alert_id);
  };

  return (
    <figure className="chart" data-testid="chart" data-mode={onCanvas ? "canvas" : "svg"}>
      <div ref={box}>
        {onCanvas ? (
          <CanvasDots placed={placed} dayList={dayList} onPick={pick} g={g} />
        ) : (
          // biome-ignore lint/a11y/useKeyWithClickEvents: a mouse shortcut only; keyboard users reach every alert through the table under the chart and the "Read these first" list
          <svg
            viewBox={`0 0 ${W} ${H}`}
            role="img"
            aria-labelledby="chart-title chart-caption"
            className="dots"
            onClick={(e) => {
              const box = e.currentTarget.getBoundingClientRect();
              pick(
                ((e.clientX - box.left) / box.width) * W,
                ((e.clientY - box.top) / box.height) * H,
              );
            }}
          >
            <title id="chart-title">Logins by day and hour of day</title>
            <Axes dayList={dayList} g={g} />
            <g>
              {placed.map((p, i) => (
                <path
                  // biome-ignore lint/suspicious/noArrayIndexKey: dots have no identity of their own
                  key={i}
                  d={path(p)}
                  fill={filled(p.d) ? colour(p.d) : "none"}
                  stroke={colour(p.d)}
                  strokeWidth={filled(p.d) ? 0.6 : 1.2}
                  data-alert={p.d.alert_id ?? undefined}
                  className={p.d.alert_id !== null ? "alert-dot" : undefined}
                />
              ))}
            </g>
          </svg>
        )}
      </div>
      <figcaption id="chart-caption">
        Every login in the window as a dot: day across, hour of day up. {dots.length} dot
        {dots.length === 1 ? "" : "s"}
        {onCanvas ? `, drawn on a canvas because there are more than ${CANVAS_OVER}` : ""}. Click a
        filled dot to open its alert, or use the table below.
      </figcaption>
      <Legend />
    </figure>
  );
}

function CanvasDots({
  placed,
  dayList,
  onPick,
  g,
}: {
  placed: Placed[];
  dayList: string[];
  onPick: (x: number, y: number) => void;
  g: Geom;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const { W, H } = g;
  useEffect(() => {
    const c = ref.current;
    const ctx = c?.getContext("2d");
    if (!c || !ctx) return;
    const scale = window.devicePixelRatio || 1;
    c.width = Math.round(W * scale);
    c.height = Math.round(H * scale);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, W, H);
    for (const p of placed) {
      const shape = new Path2D(path(p));
      if (filled(p.d)) {
        ctx.fillStyle = colour(p.d);
        ctx.fill(shape);
      } else {
        ctx.strokeStyle = colour(p.d);
        ctx.lineWidth = 1.1;
        ctx.stroke(shape);
      }
    }
  }, [placed, W, H]);
  return (
    <div className="canvas-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} className="dots under" aria-hidden="true">
        <Axes dayList={dayList} g={g} />
      </svg>
      <canvas
        ref={ref}
        className="dots over"
        role="img"
        aria-labelledby="chart-caption"
        onClick={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          onPick(
            ((e.clientX - box.left) / box.width) * W,
            ((e.clientY - box.top) / box.height) * H,
          );
        }}
      />
    </div>
  );
}

function Legend() {
  const item = (kind: Dot["kind"], label: string, level: Dot["level"] = null) => {
    const d = { kind, level, alert_id: kind.startsWith("alert") ? 1 : null } as Dot;
    const p = { d, x: 8, y: 8, r: 3.2 };
    return (
      <li>
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
          <path
            d={path(p)}
            fill={filled(d) ? colour(d) : "none"}
            stroke={colour(d)}
            strokeWidth={filled(d) ? 0.6 : 1.4}
          />
        </svg>{" "}
        {label}
      </li>
    );
  };
  return (
    <ul className="legend" aria-label="Legend">
      {item("success", "Successful login")}
      {item("failure", "Failed login")}
      {item("alert_success", "Successful login in an alert")}
      {item("alert_failure", "Failed login in an alert")}
      {item("alert_failure", "In a High alert", "High")}
      <li>
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
          <rect x="1" y="4" width="14" height="8" className="night-band" />
        </svg>{" "}
        Shaded band, labelled 1–4: 1–4 a.m. company time, when the night rule applies
      </li>
    </ul>
  );
}

export function DotTable({ dots, tz }: { dots: Dot[]; tz: string }) {
  const rows = useMemo(() => {
    const by = new Map<string, { ok: number; bad: number; inAlert: number; alerts: Set<number> }>();
    for (const d of dots) {
      const r = by.get(d.day) ?? { ok: 0, bad: 0, inAlert: 0, alerts: new Set<number>() };
      if (d.kind.endsWith("success")) r.ok += d.count;
      else r.bad += d.count;
      if (d.alert_id !== null) {
        r.inAlert += d.count;
        r.alerts.add(d.alert_id);
      }
      by.set(d.day, r);
    }
    return [...by.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1));
  }, [dots]);
  return (
    <details className="dot-table">
      <summary>Show these logins as a table</summary>
      <table data-testid="dot-table">
        <caption>Logins per day, company time ({tz})</caption>
        <thead>
          <tr>
            <th scope="col">Day</th>
            <th scope="col">Successful</th>
            <th scope="col">Failed</th>
            <th scope="col">In alerts</th>
            <th scope="col">Alerts</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([day, r]) => (
            <tr key={day}>
              <th scope="row">{day}</th>
              <td>{r.ok}</td>
              <td>{r.bad}</td>
              <td>{r.inAlert}</td>
              <td>
                {[...r.alerts].slice(0, 12).map((id) => (
                  <a key={id} href={alertHref(id)} className="chip">
                    #{id}
                  </a>
                ))}
                {r.alerts.size > 12 ? ` and ${r.alerts.size - 12} more` : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
