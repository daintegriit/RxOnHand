import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { api, type DrugDetail as Detail, type ForecastData, type ModuleResult } from "../api";
import ForecastChart from "../components/ForecastChart";

export default function DrugDetail() {
  const { drugId } = useParams();
  const id = Number(drugId);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [forecast, setForecast] = useState<ModuleResult<ForecastData> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.drug(id).then(setDetail).catch((e) => setError((e as Error).message));
    api.forecast(id).then(setForecast).catch((e) => setError((e as Error).message));
  }, [id]);

  if (error) return <div className="notice critical">{error}</div>;
  if (!detail) return <div className="empty">Loading item.</div>;

  const data = forecast?.data;
  const backtest = data?.backtest;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{detail.drug.name} <span className="muted">{detail.drug.strength}</span></h1>
          <p className="muted" style={{ marginBottom: 0 }}>
            {detail.drug.generic_name} · <span className="mono">{detail.drug.ndc_code}</span>
          </p>
        </div>
        <div style={{ textAlign: "right" }}>
          <div className="mono" style={{ fontSize: 24 }}>{detail.on_hand.toLocaleString()}</div>
          <div className="muted" style={{ fontSize: 13 }}>units on hand here</div>
        </div>
      </div>

      <div className="stack">
        {data && data.forecast.length > 0 && (
          <div className="panel">
            <div className="spread" style={{ marginBottom: 12 }}>
              <h2>Projected demand</h2>
              <span className="tag">{forecast?.confidence} confidence</span>
            </div>
            <ForecastChart points={data.forecast} onHand={data.on_hand} />
            <div className="row" style={{ marginTop: 14, gap: 28 }}>
              <Figure label="Reorder point" value={Math.round(data.reorder_point).toLocaleString()} />
              <Figure label="Safety stock" value={Math.round(data.safety_stock).toLocaleString()} />
              <Figure label="Daily demand" value={data.mean_daily_demand.toFixed(1)} />
              <Figure
                label="Order now"
                value={data.should_order_now ? `${data.recommended_order_units} units` : "No"}
              />
            </div>
            {backtest?.status === "ok" && (
              <p className="muted" style={{ fontSize: 13, marginTop: 14, marginBottom: 0 }}>
                Backtested over {backtest.folds} weeks: average error {backtest.model_mae} units/day
                against {backtest.seasonal_naive_mae} for a last-week-repeats baseline
                {backtest.beats_baseline ? "" : " — the baseline is currently the better estimate"}.
              </p>
            )}
            {forecast?.notes.map((note) => (
              <div className="notice" key={note} style={{ marginTop: 10 }}>{note}</div>
            ))}
          </div>
        )}

        <div>
          <h2 style={{ marginBottom: 10 }}>Lots on the shelf</h2>
          <table>
            <thead>
              <tr>
                <th>Lot</th>
                <th className="num">Units</th>
                <th>Expires</th>
                <th className="num">Unit cost</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {detail.batches.map((batch) => (
                <tr key={batch.id}>
                  <td className="mono">{batch.lot_number}</td>
                  <td className="num">{batch.quantity_on_hand.toLocaleString()}</td>
                  <td>{batch.expiry_date}</td>
                  <td className="num">${batch.unit_cost.toFixed(2)}</td>
                  <td>
                    {batch.quarantined ? (
                      <span className="tag critical">Held — recall</span>
                    ) : (
                      <span className="muted">Sellable</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted" style={{ fontSize: 13, marginTop: 10 }}>
            Dispensing always draws from the lot nearest expiry.
          </p>
        </div>
      </div>
    </>
  );
}

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="mono" style={{ fontSize: 19 }}>{value}</div>
      <div className="muted" style={{ fontSize: 13 }}>{label}</div>
    </div>
  );
}
