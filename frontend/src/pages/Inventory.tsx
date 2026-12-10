import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { api, type DrugStock } from "../api";

function expiryTone(iso: string | null): string {
  if (!iso) return "";
  const days = (new Date(iso).getTime() - Date.now()) / 86_400_000;
  if (days < 30) return "critical";
  if (days < 90) return "caution";
  return "";
}

export default function Inventory() {
  const [rows, setRows] = useState<DrugStock[]>([]);
  const [query, setQuery] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => {
      api.drugs(query).then(setRows).catch(() => undefined);
    }, 200);
    return () => clearTimeout(timer);
  }, [query]);

  return (
    <>
      <div className="page-head">
        <h1>Inventory</h1>
        <input
          placeholder="Search by name"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{ width: 240 }}
        />
      </div>

      {rows.length === 0 ? (
        <div className="empty">
          Nothing matches that name. Try the generic name, or clear the search to see the full shelf.
        </div>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Item</th>
              <th>NDC</th>
              <th className="num">On hand</th>
              <th className="num">Lots</th>
              <th>First expiry</th>
              <th className="num">Price</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>
                  <Link to={`/staff/inventory/${row.id}`}>{row.name}</Link>{" "}
                  <span className="muted">{row.strength} {row.form}</span>
                  {row.controlled_schedule && (
                    <> <span className="tag controlled">{row.controlled_schedule}</span></>
                  )}
                </td>
                <td className="mono">{row.ndc_code}</td>
                <td className="num">{row.on_hand.toLocaleString()}</td>
                <td className="num">{row.lots}</td>
                {/* The tone goes on a span, not on the cell. A .tag is an
                    inline-block with a border, and a table cell is neither;
                    applied to the <td> it drew a pill that overflowed the
                    row rather than sitting inside it. */}
                <td>
                  <span className={`when ${expiryTone(row.earliest_expiry)}`.trim()}>
                    {row.earliest_expiry ?? "—"}
                  </span>
                </td>
                <td className="num">${row.unit_price.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
