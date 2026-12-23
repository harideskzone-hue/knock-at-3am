import { type MouseEvent, useEffect, useMemo, useRef, useState } from "react";
import type { AlertMark, Dot, Level } from "./api";
import { RULE_WORDS } from "./common";
import { alertHref } from "./route";
import { num } from "./time";

const LEFT = 48;
const RIGHT = 8;
const TOP = 10;
const BOTTOM = 26;

/* The chart is drawn at the width it is shown at, so its text stays readable on a phone. */
type Geom = { W: number; H: number; PLOT_W: number; PLOT_H: number };
function geom(width: number): Geom {
  const W = Math.max(300, Math.min(1400, Math.round(width)));
  const H = W < 600 ? 280 : 344;
  return { W, H, PLOT_W: W - LEFT - RIGHT, PLOT_H: H - TOP - BOTTOM };
}
export const CANVAS_OVER = 1500; // more dots than this are drawn on a canvas
export const HIT_R = 8; // a click or pointer this close to an alert dot is on it (chart units)
const SPREAD = 0.8; // dots use this share of their day's width

const COLOURS = { High: "#cb2334", Medium: "#4a41c6", Low: "#2f3b52" }; // the alert's level
const LIGHT = "#8f99ae"; // logins in no alert: quiet

function colour(d: Dot): string {
  return d.alert_id === null || d.level === null ? LIGHT : COLOURS[d.level as Level];
}

/** A fixed number in [-0.5, 0.5) from the record id: where its dot sits inside its day.
 *  Golden-ratio hashing, so neighbouring ids land far apart. The time of day is never moved. */
export function spread(id: number): number {
  return (Math.imul(id, 0x9e3779b1) >>> 0) / 2 ** 32 - 0.5;
}

type Placed = { d: Dot; x: number; y: number; r: number; pos: number };

const yOf = (g: Geom, minute: number) => TOP + (1 - minute / 1440) * g.PLOT_H;

function path(p: { d: Dot; x: number; y: number; r: number }): string {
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

const filled = (d: Dot) => d.kind !== "failure"; // a failed login is a cross
const round1 = (v: number) => Math.round(v * 10) / 10;

const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const dayMonth = (d: string) => `${Number(d.slice(8))} ${MONTHS[Number(d.slice(5, 7)) - 1] ?? ""}`;

function Axes({ dayList, g }: { dayList: string[]; g: Geom }) {
  const { W, H, PLOT_W } = g;
  const y = (m: number) => yOf(g, m);
  const col = PLOT_W / Math.max(1, dayList.length);
  const step = Math.max(1, Math.ceil(dayList.length / (W < 600 ? 5 : 10)));
  return (
    <g>
      <rect x={LEFT} y={y(240)} width={PLOT_W} height={y(60) - y(240)} className="night-band" />
      <text x={W - RIGHT - 8} y={y(240) - 5} textAnchor="end" className="night-label">
        1 to 4 a.m.
      </text>
      {[0, 4, 8, 12, 16, 20, 24].map((h) => (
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
            {dayMonth(d)}
          </text>
        ) : null,
      )}
    </g>
  );
}

type Tip = { p: Placed; left: number; top: number };

export function DotChart({
  dots,
  days,
  marks,
  onOpen,
}: {
  dots: Dot[];
  days: string[];
  marks: AlertMark[];
  onOpen: (id: number) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(900);
  const [tip, setTip] = useState<Tip | null>(null);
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
  const byId = useMemo(() => new Map(marks.map((m) => [m.id, m])), [marks]);
  const placed = useMemo<Placed[]>(() => {
    const col = g.PLOT_W / Math.max(1, days.length);
    const index = new Map(days.map((d, i) => [d, i]));
    const out = dots.map((d) => {
      const inAlert = d.alert_id !== null;
      const grow = Math.log2(Math.max(1, d.count));
      return {
        d,
        x: LEFT + ((index.get(d.day) ?? 0) + 0.5 + SPREAD * spread(d.id)) * col,
        y: yOf(g, d.minute),
        r: inAlert ? Math.min(6, 3.4 + grow) : Math.min(5, 1.45 + grow),
        pos: inAlert ? (byId.get(d.alert_id ?? 0)?.position ?? 1e9) : Number.POSITIVE_INFINITY,
      };
    });
    // normal logins first, then alert dots, the worst placed drawn last (on top)
    return out.sort((a, b) => b.pos - a.pos);
  }, [dots, days, g, byId]);
  const onCanvas = dots.length > CANVAS_OVER;
  const k = width / W; // chart units to CSS pixels

  /** The alert dot under a point (chart units): of several, the worst placed. */
  const pick = (px: number, py: number): Placed | null => {
    let best: Placed | null = null;
    for (const p of placed) {
      if (p.d.alert_id === null) continue;
      if ((p.x - px) ** 2 + (p.y - py) ** 2 > HIT_R ** 2) continue;
      if (best === null || p.pos < best.pos) best = p;
    }
    return best;
  };
  const at = (e: MouseEvent<Element>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return {
      x: ((e.clientX - r.left) / r.width) * W,
      y: ((e.clientY - r.top) / r.height) * H,
      left: e.clientX - r.left,
      top: e.clientY - r.top,
    };
  };
  const handlers = {
    onClick: (e: MouseEvent<Element>) => {
      const q = at(e);
      const p = pick(q.x, q.y);
      if (p?.d.alert_id) onOpen(p.d.alert_id);
    },
    onMouseMove: (e: MouseEvent<Element>) => {
      const q = at(e);
      const p = pick(q.x, q.y);
      setTip(p ? { p, left: q.left, top: q.top } : null);
    },
    onMouseLeave: () => setTip(null),
    style: { cursor: tip ? "pointer" : "default" },
  };
  const tipMark = tip ? byId.get(tip.p.d.alert_id ?? 0) : undefined;

  return (
    <figure className="chart" data-testid="chart" data-mode={onCanvas ? "canvas" : "svg"}>
      <div ref={box} className="chart-box">
        {onCanvas ? (
          <CanvasDots
            placed={placed}
            dayList={days}
            g={g}
            hits={JSON.stringify(
              placed
                .filter((p) => p.d.alert_id !== null)
                .map((p) => [p.d.alert_id, round1(p.x * k), round1(p.y * k)]),
            )}
            hitRadius={round1(HIT_R * k)}
            width={width}
            handlers={handlers}
          />
        ) : (
          // Clicks are a mouse shortcut only: keyboard users reach every alert through the
          // table under the chart and the "Read these first" list.
          <svg
            viewBox={`0 0 ${W} ${H}`}
            role="img"
            aria-labelledby="chart-title chart-caption"
            className="dots"
            {...handlers}
          >
            <title id="chart-title">Logins by day and time of day</title>
            <Axes dayList={days} g={g} />
            <g>
              {placed.map((p) => (
                <path
                  key={p.d.id}
                  d={path(p)}
                  fill={filled(p.d) ? colour(p.d) : "none"}
                  stroke={colour(p.d)}
                  strokeWidth={filled(p.d) ? 0.6 : 1}
                  data-id={p.d.id}
                  data-x={round1(p.x)}
                  data-y={round1(p.y)}
                  data-r={p.r}
                  data-alert={p.d.alert_id ?? undefined}
                  className={p.d.alert_id !== null ? "alert-dot" : undefined}
                />
              ))}
            </g>
          </svg>
        )}
        {tip && tipMark && (
          <div
            className="dot-tip"
            data-testid="dot-tip"
            aria-hidden="true"
            style={
              // stays inside the chart: right of the pointer on the left half, left of it after
              tip.left < width / 2
                ? { left: tip.left + 12, top: Math.max(0, tip.top - 30) }
                : { right: width - tip.left + 12, top: Math.max(0, tip.top - 30) }
            }
          >
            {tipMark.level} · {tipMark.user_name} · {RULE_WORDS[tipMark.rule]}, place{" "}
            {tipMark.position}. Click to open.
          </div>
        )}
      </div>
      <figcaption id="chart-caption">
        Each dot is one login: day across, company time up. Click a coloured dot to open its alert.
      </figcaption>
      <ChartNotes n={dots.length} onCanvas={onCanvas} />
    </figure>
  );
}

function CanvasDots({
  placed,
  dayList,
  g,
  hits,
  hitRadius,
  width,
  handlers,
}: {
  placed: Placed[];
  dayList: string[];
  g: Geom;
  hits: string;
  hitRadius: number;
  width: number;
  handlers: {
    onClick: (e: MouseEvent<Element>) => void;
    onMouseMove: (e: MouseEvent<Element>) => void;
    onMouseLeave: () => void;
    style: { cursor: string };
  };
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
    const ringed = placed.filter((p) => p.pos === 1).at(-1); // the alert to read first
    for (const p of placed) {
      const shape = new Path2D(path(p));
      if (filled(p.d)) {
        ctx.fillStyle = colour(p.d);
        ctx.fill(shape);
      } else {
        ctx.strokeStyle = colour(p.d);
        ctx.lineWidth = 1;
        ctx.stroke(shape);
      }
      if (p === ringed) {
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r + 5, 0, 2 * Math.PI);
        ctx.strokeStyle = COLOURS.High;
        ctx.lineWidth = 1.4;
        ctx.stroke();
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
        data-hits={hits}
        data-hit-radius={hitRadius}
        data-width={width}
        {...handlers}
      />
    </div>
  );
}

function Swatch({ d, r = 3.6 }: { d: Dot; r?: number }) {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
      <path
        d={path({ d, x: 8, y: 8, r })}
        fill={filled(d) ? colour(d) : "none"}
        stroke={colour(d)}
        strokeWidth={filled(d) ? 0.6 : 1.4}
      />
    </svg>
  );
}
const sample = (kind: Dot["kind"], level: Dot["level"] = null) =>
  ({ kind, level, alert_id: level ? 1 : null }) as Dot;

export function Legend() {
  return (
    <ul className="legend" aria-label="Legend: the alert a login is in">
      {(["High", "Medium", "Low"] as const).map((lv) => (
        <li key={lv}>
          <Swatch d={sample("alert_success", lv)} /> {lv}
        </li>
      ))}
      <li>
        <Swatch d={sample("success")} r={2.4} /> No alert
      </li>
    </ul>
  );
}

/** Shapes and drawing notes, one click away so the chart itself stays calm. */
export function ChartNotes({ n, onCanvas }: { n: number; onCanvas: boolean }) {
  return (
    <details className="chart-notes">
      <summary>How to read this chart</summary>
      <ul className="legend">
        <li>
          <Swatch d={sample("alert_success", "Low")} /> Successful login in an alert
        </li>
        <li>
          <Swatch d={sample("alert_failure", "Low")} /> Failed login in an alert
        </li>
        <li>
          <Swatch d={sample("success")} r={2.4} /> Successful login
        </li>
        <li>
          <Swatch d={sample("failure")} r={2.4} /> Failed login
        </li>
      </ul>
      <p className="note">
        The shaded band is 1 to 4 a.m. company time, when the night rule applies. The ring marks the
        alert to read first. Inside its day a dot is moved sideways only; its height is its exact
        time. {num(n)} dot{n === 1 ? "" : "s"}
        {onCanvas ? `, drawn on a canvas because there are more than ${num(CANVAS_OVER)}` : ""}.
        Where alert dots overlap, the worst placed opens.
      </p>
    </details>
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
