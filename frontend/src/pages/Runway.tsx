import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { api, type NightlyResult, type RunwayResponse, type RunwayRow } from "../api";

const SCALE_DAYS = 60; // the width of the track; anything past this is "plenty"

function band(row: RunwayRow): "critical" | "caution" | "steady" {
  if (row.days_of_supply === null) return "steady";
  if (row.days_of_supply <= row.lead_time_days) return "critical";
  if (row.days_of_supply <= row.lead_time_days * 2) return "caution";
  return "steady";
}

export default function Runway() {
  const [data, setData] = useState<RunwayResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [nightly, setNightly] = useState<NightlyResult | null>(null);
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    api.runway().then(setData).catch((e) => setError((e as Error).message));
  }, []);

  if (!data) {
    return error ? (
      <div className="notice critical">{error}</div>
    ) : (
      <div className="empty">Loading stock positions.</div>
    );
  }

  const urgent = data.drugs.filter((d) => band(d) === "critical");

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Runway</h1>
          <p className="muted" style={{ marginBottom: 0 }}>
            How long each item lasts at this counter, against the time it takes to restock it.
          </p>
        </div>
        <button
          disabled={checking}
          onClick={() => {
            setChecking(true);
            setError(null);
            api
              .runNightly()
              .then(setNightly)
              .catch((e) => setError((e as Error).message))
              .finally(() => setChecking(false));
          }}
          title="Runs expiry, anomaly and transfer checks and writes alerts"
        >
          {checking ? "Running checks" : "Run checks now"}
        </button>
      </div>

      {error && <div className="notice critical" style={{ marginBottom: 16 }}>{error}</div>}

      {nightly && (
        <div className="stack" style={{ marginBottom: 16, gap: 8 }}>
          <div className="notice">
            {nightly.expiry_lots_at_risk} lots at risk of expiring (${nightly.projected_waste_value}),{" "}
            {nightly.volume_flags} dispensing flags, {nightly.early_refill_flags} early refills,{" "}
            {nightly.transfer_suggestions} transfer suggestions, {nightly.reorder_suggestions} to reorder.
            See Alerts.
          </div>
          {/* A feed that could not be read is reported as such. Folding it into
              "0 recalls" would turn an outage into a clean bill of health. */}
          {nightly.recalls.checked === null ? (
            <div className="notice critical">
              Recalls were not checked: {nightly.recalls.error}
            </div>
          ) : (
            <div className="notice">
              {nightly.recalls.checked} recall notices checked
              {nightly.recalls.quarantined ? `, ${nightly.recalls.quarantined} lots quarantined` : ""}
              {nightly.recalls.needs_review ? `, ${nightly.recalls.needs_review} need a pharmacist to read them` : ""}.
            </div>
          )}
        </div>
      )}

      {urgent.length > 0 && (
        <p>
          <strong>{urgent.length} item{urgent.length === 1 ? "" : "s"}</strong> will run out before a
          wholesaler order could arrive.
        </p>
      )}

      <div className="runway">
        {data.drugs.map((row) => {
          const days = row.days_of_supply;
          const width = days === null ? 0 : Math.min((days / SCALE_DAYS) * 100, 100);
          const leadAt = Math.min((row.lead_time_days / SCALE_DAYS) * 100, 100);
          return (
            <div className="runway-row" key={row.drug_id}>
              <Link className="runway-name" to={`/staff/inventory/${row.drug_id}`}>
                <strong>{row.name}</strong>
                <span className="dose">{row.strength}</span>
                {row.controlled_schedule && (
                  <>
                    {" "}
                    <span className="tag controlled">{row.controlled_schedule}</span>
                  </>
                )}
              </Link>
              <div className="track">
                <div className={`track-fill ${band(row)}`} style={{ width: `${width}%` }} />
                <div className="track-lead" style={{ left: `${leadAt}%` }} data-label={`${row.lead_time_days}d lead`} />
              </div>
              <div className="runway-days">
                {days === null ? "—" : `${days}d`}
                <small>{row.on_hand.toLocaleString()} units</small>
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}
