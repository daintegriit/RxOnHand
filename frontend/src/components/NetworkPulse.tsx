import { useEffect, useRef, useState } from "react";

import type { DataMode, NetworkShape } from "../api";
import { publicApi } from "../api";
import { TRISTATE } from "./tristate";

/** The chain, drawn from its real coordinates, with a pulse running through it.
 *
 *  This is the one bold element on the page, and it earns the space by being
 *  true: every dot is a pharmacy that exists, plotted from the latitude and
 *  longitude the Census geocoder returned for its street address. Nothing here
 *  is decoration standing in for data.
 *
 *  The trace is an ECG. It was chosen when the product was called RxPulse and
 *  the name did half the explaining; under RxOnHand it has to stand on its
 *  own, and it does: a pulse is the one line everyone reads without being
 *  taught, and what it says here -- this chain is up, these numbers are
 *  live -- is exactly what a reader needs to know before trusting a stock
 *  figure. It runs continuously rather than on a trigger, because a vital
 *  sign that stops is not a neutral absence, and it holds still under
 *  prefers-reduced-motion, where a static trace carries the same meaning.
 */

const W = 560;
const MAP_H = 280;
const STRIP_H = 56;
const H = MAP_H + STRIP_H;

/** Two branches this far apart or less can realistically trade stock by
 *  courier in a day. Stated here rather than buried, because the lines on the
 *  chart mean exactly this and nothing more. */
const COURIER_MILES = 25;

/** Great-circle distance in miles. The same haversine the API uses to sort
 *  pharmacies by distance, so the chart and the search agree about how far
 *  apart two counters are. */
function milesApart(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const R = 3958.7613;
  const toRad = (d: number) => (d * Math.PI) / 180;
  const dLat = toRad(b.lat - a.lat);
  const dLon = toRad(b.lon - a.lon);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

/** One ECG period as a path fragment, at a given x offset. */
function beat(x: number, mid: number, scale: number): string {
  return (
    `L${x + 10} ${mid} L${x + 16} ${mid - 3 * scale} L${x + 22} ${mid} ` +
    `L${x + 30} ${mid + 4 * scale} L${x + 36} ${mid - 26 * scale} ` +
    `L${x + 42} ${mid + 14 * scale} L${x + 48} ${mid} L${x + 70} ${mid}`
  );
}

function trace(mid: number, scale: number): string {
  let d = `M0 ${mid}`;
  for (let x = 0; x < W + 80; x += 80) d += beat(x, mid, scale);
  return d;
}

export default function NetworkPulse({ mode }: { mode: DataMode }) {
  const [net, setNet] = useState<NetworkShape | null>(null);
  const [drawn, setDrawn] = useState(false);
  const frame = useRef<number | null>(null);

  useEffect(() => {
    let live = true;
    publicApi
      .network(mode)
      .then((n) => live && setNet(n))
      .catch(() => live && setNet(null));
    return () => {
      live = false;
      if (frame.current) cancelAnimationFrame(frame.current);
    };
  }, [mode]);

  useEffect(() => {
    if (!net) return;
    // One frame's delay so the dots start from their hidden state and the
    // browser has something to transition from.
    frame.current = requestAnimationFrame(() => setDrawn(true));
  }, [net]);

  if (!net || net.points.length === 0) return null;

  // Equirectangular, with longitude scaled by cos(latitude) so the region is
  // not stretched sideways. At this extent a conformal projection would move
  // nothing a reader could see.
  //
  // The frame is fitted to the branches rather than to the states. New York
  // reaches Lake Erie; fitting the whole state would put every pharmacy in
  // one corner of the panel. So this is a viewport onto the region, with the
  // coastline running off the edges the way a map does, and the aspect ratio
  // is held so the land keeps its shape.
  const lats = net.points.map((p) => p.lat);
  const lons = net.points.map((p) => p.lon);
  const midLat = (Math.min(...lats) + Math.max(...lats)) / 2;
  const k = Math.cos((midLat * Math.PI) / 180);

  const MARGIN = 0.22; // degrees of breathing room around the outermost branch
  const bx0 = Math.min(...lons) * k - MARGIN * k;
  const bx1 = Math.max(...lons) * k + MARGIN * k;
  const by0 = Math.min(...lats) - MARGIN;
  const by1 = Math.max(...lats) + MARGIN;

  // One scale for both axes, so a mile north looks like a mile east.
  const scale = Math.min(W / Math.max(bx1 - bx0, 1e-6), MAP_H / Math.max(by1 - by0, 1e-6));
  const ox = (W - (bx1 - bx0) * scale) / 2;
  const oy = (MAP_H - (by1 - by0) * scale) / 2;

  const project = (lon: number, lat: number): [number, number] => [
    ox + (lon * k - bx0) * scale,
    // Latitude increases northward; screen y increases downward.
    oy + (by1 - lat) * scale,
  ];

  const land = TRISTATE.map((ring) => {
    const [first, ...rest] = ring.map(([lon, lat]) => project(lon, lat));
    return `M${first[0].toFixed(1)} ${first[1].toFixed(1)}` +
      rest.map(([x, y]) => `L${x.toFixed(1)} ${y.toFixed(1)}`).join("") + "Z";
  });

  const placed = net.points.map((p, i) => {
    const [x, y] = project(p.lon, p.lat);
    return { key: i, x, y };
  });

  // Branch pairs within COURIER_MILES of each other by road-less straight
  // line: close enough that moving stock between them is worth doing rather
  // than ordering in.
  //
  // The threshold is in miles, computed from the real coordinates. The first
  // version used a fraction of the canvas diagonal, which is a distance in
  // pixels -- it changed with the window's aspect ratio and meant nothing
  // about geography. Lines drawn that way are decoration shaped like data,
  // which is worse than no lines, because a reader assumes a line means
  // something.
  const links: { key: string; x1: number; y1: number; x2: number; y2: number }[] = [];
  for (let i = 0; i < net.points.length; i++) {
    for (let j = i + 1; j < net.points.length; j++) {
      if (milesApart(net.points[i], net.points[j]) <= COURIER_MILES) {
        links.push({
          key: `${i}-${j}`,
          x1: placed[i].x,
          y1: placed[i].y,
          x2: placed[j].x,
          y2: placed[j].y,
        });
      }
    }
  }

  return (
    <figure className={`network ${drawn ? "drawn" : ""}`} aria-hidden="true">
      <svg viewBox={`0 0 ${W} ${H}`} role="presentation">
        <defs>
          <linearGradient id="pulse-fade" x1="0" x2="1">
            <stop offset="0" stopColor="var(--brand)" stopOpacity="0" />
            <stop offset="0.35" stopColor="var(--brand)" stopOpacity="0.9" />
            <stop offset="1" stopColor="var(--brand)" stopOpacity="0" />
          </linearGradient>
        </defs>

        <clipPath id="net-frame">
          <rect x="0" y="0" width={W} height={MAP_H} rx="10" />
        </clipPath>

        <g clipPath="url(#net-frame)">
          <rect x="0" y="0" width={W} height={MAP_H} className="sea" />
          {land.map((d, i) => (
            <path key={i} className="land" d={d} />
          ))}
        </g>

        <g clipPath="url(#net-frame)" className="links">
          {links.map((l) => (
            <line key={l.key} x1={l.x1} y1={l.y1} x2={l.x2} y2={l.y2} />
          ))}
        </g>

        {placed.map((p, i) => (
          <g key={p.key} className="site" style={{ ["--i" as string]: i }}>
            <circle className="site-halo" cx={p.x} cy={p.y} r="13" />
            <circle className="site-ring" cx={p.x} cy={p.y} r="6.5" />
            <circle className="site-dot" cx={p.x} cy={p.y} r="3" />
          </g>
        ))}

        {/* The trace sits under the map rather than across it. Where the
            counters are, and that the chain is running, are two separate
            statements; drawn on top of each other they read as neither. */}
        <g transform={`translate(0 ${MAP_H})`}>
          <path className="pulse-flat" d={trace(STRIP_H / 2, 0)} />
          <path className="pulse-live" d={trace(STRIP_H / 2, 0.62)} stroke="url(#pulse-fade)" />
        </g>
      </svg>

      <figcaption>
        <span className="net-stats">
          <strong>{net.pharmacies}</strong> pharmacies across {net.states.join(", ")} ·{" "}
          <strong>{net.medications}</strong> medications
          {net.medications_priced > 0 && (
            <>
              {" "}· <strong>{net.medications_priced}</strong> with a published CMS price
            </>
          )}
        </span>
        <span className="net-key">
          Each point is a branch, placed by its real coordinates. Lines join branches
          within {COURIER_MILES} miles of each other — close enough to move stock between.
        </span>
      </figcaption>
    </figure>
  );
}
