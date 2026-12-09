import { useEffect, useState } from "react";

import { api, type Alert } from "../api";

const LABELS: Record<string, string> = {
  expiry_risk: "Expiry",
  dispense_anomaly: "Dispensing",
  transfer_suggestion: "Transfer",
  stockout_risk: "Stock-out",
  reorder_due: "Reorder",
  recall: "Recall",
};

export default function Alerts() {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    api.alerts().then(setAlerts).finally(() => setLoaded(true));
  }, []);

  async function acknowledge(id: number) {
    await api.acknowledge(id);
    setAlerts((current) => current.filter((a) => a.id !== id));
  }

  if (loaded && alerts.length === 0) {
    return (
      <>
        <div className="page-head"><h1>Alerts</h1></div>
        <div className="empty">
          Nothing needs attention. Checks run overnight, or press “Run checks now” on the Runway page
          to look again.
        </div>
      </>
    );
  }

  return (
    <>
      <div className="page-head">
        <h1>Alerts</h1>
        <span className="muted">{alerts.length} open</span>
      </div>
      <div className="stack">
        {alerts.map((alert) => (
          <div className="panel" key={alert.id}>
            <div className="spread">
              <div>
                <div className="row" style={{ marginBottom: 6 }}>
                  <span className={`tag ${alert.severity === "critical" ? "critical" : alert.severity === "warning" ? "caution" : ""}`}>
                    {LABELS[alert.kind] ?? alert.kind}
                  </span>
                  <span className="muted" style={{ fontSize: 13 }}>
                    {new Date(alert.created_at).toLocaleDateString()}
                  </span>
                </div>
                <h3>{alert.title}</h3>
                <p className="muted" style={{ margin: "4px 0 0" }}>{alert.detail}</p>
              </div>
              <button onClick={() => acknowledge(alert.id)}>Acknowledge</button>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
