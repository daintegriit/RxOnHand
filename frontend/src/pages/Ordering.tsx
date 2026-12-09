import { useCallback, useEffect, useState } from "react";

import {
  api,
  type PurchaseOrder,
  type PurchaseOrderLineRow,
  type Receipt,
  type Suggestion,
} from "../api";

export default function Ordering() {
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [picked, setPicked] = useState<Record<number, number>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    Promise.all([api.suggestions(), api.orders()])
      .then(([s, o]) => {
        setSuggestions(s.suggestions);
        setOrders(o.orders);
      })
      .catch((e) => setError((e as Error).message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  function toggle(row: Suggestion) {
    setPicked((current) => {
      const next = { ...current };
      if (next[row.drug_id] === undefined) next[row.drug_id] = row.recommended_units;
      else delete next[row.drug_id];
      return next;
    });
  }

  /** Orders go to one supplier each, so the basket splits along supplier lines. */
  const bySupplier = suggestions
    .filter((row) => picked[row.drug_id] !== undefined && row.supplier_id !== null)
    .reduce<Record<number, Suggestion[]>>((acc, row) => {
      const key = row.supplier_id as number;
      (acc[key] ||= []).push(row);
      return acc;
    }, {});

  async function placeOrders() {
    setError(null);
    try {
      const created = await Promise.all(
        Object.entries(bySupplier).map(([supplierId, rows]) =>
          api.createOrder(
            Number(supplierId),
            rows.map((row) => ({
              drug_id: row.drug_id,
              quantity: picked[row.drug_id],
              unit_cost: row.unit_cost,
              forecast_note: row.forecast_note,
            })),
          ),
        ),
      );
      setPicked({});
      setNotice(
        `${created.length} draft order${created.length === 1 ? "" : "s"} created. ` +
          "Submit when you're ready to send them.",
      );
      load();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const basketCost = Object.entries(picked).reduce((total, [drugId, units]) => {
    const row = suggestions.find((s) => s.drug_id === Number(drugId));
    return total + (row ? row.unit_cost * units : 0);
  }, 0);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Ordering</h1>
          <p className="muted" style={{ marginBottom: 0 }}>
            What the forecast says to reorder, and what's already on its way.
          </p>
        </div>
        <button onClick={load}>Refresh</button>
      </div>

      {error && <div className="notice critical" style={{ marginBottom: 16 }}>{error}</div>}
      {notice && <div className="notice" style={{ marginBottom: 16 }}>{notice}</div>}

      <h2 style={{ marginBottom: 10 }}>Suggested</h2>
      {loading ? (
        <div className="empty">Working out what's short.</div>
      ) : suggestions.length === 0 ? (
        <div className="empty">
          Nothing is below its reorder point at this branch. Check back after the next
          run of the overnight checks.
        </div>
      ) : (
        <>
          <table>
            <thead>
              <tr>
                <th style={{ width: 30 }} />
                <th>Item</th>
                <th>Supplier</th>
                <th className="num">On hand</th>
                <th className="num">Reorder at</th>
                <th className="num">Days left</th>
                <th className="num">Order</th>
                <th className="num">Cost</th>
                <th>Forecast</th>
              </tr>
            </thead>
            <tbody>
              {suggestions.map((row) => {
                const chosen = picked[row.drug_id];
                return (
                  <tr key={row.drug_id}>
                    <td>
                      <input
                        type="checkbox"
                        checked={chosen !== undefined}
                        onChange={() => toggle(row)}
                        aria-label={`Order ${row.drug_name}`}
                      />
                    </td>
                    <td>
                      {row.drug_name} <span className="muted">{row.strength}</span>
                    </td>
                    <td className="muted">{row.supplier_name}</td>
                    <td className="num">{row.on_hand.toLocaleString()}</td>
                    <td className="num">{Math.round(row.reorder_point).toLocaleString()}</td>
                    <td className="num">{row.days_of_supply ?? "—"}</td>
                    <td className="num">
                      {chosen === undefined ? (
                        row.recommended_units.toLocaleString()
                      ) : (
                        <input
                          type="number"
                          min={1}
                          value={chosen}
                          onChange={(e) =>
                            setPicked((c) => ({ ...c, [row.drug_id]: Number(e.target.value) }))
                          }
                          style={{ width: 80, textAlign: "right" }}
                        />
                      )}
                    </td>
                    <td className="num">
                      ${((chosen ?? row.recommended_units) * row.unit_cost).toFixed(2)}
                    </td>
                    <td>
                      <span className={`tag ${row.confidence === "high" ? "steady" : "caution"}`}>
                        {row.confidence}
                      </span>
                      {row.beats_baseline === false && (
                        <span className="tag critical" style={{ marginLeft: 4 }}>
                          below baseline
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          {Object.keys(picked).length > 0 && (
            <div className="row" style={{ marginTop: 14 }}>
              <button className="primary" onClick={placeOrders}>
                Create {Object.keys(bySupplier).length} order
                {Object.keys(bySupplier).length === 1 ? "" : "s"}
              </button>
              <span className="muted">
                {Object.keys(picked).length} items, about ${basketCost.toFixed(2)}, split by supplier
              </span>
            </div>
          )}
        </>
      )}

      <h2 style={{ margin: "36px 0 10px" }}>Open orders</h2>
      {orders.length === 0 ? (
        <div className="empty">No orders outstanding.</div>
      ) : (
        <div className="stack">
          {orders.map((order) => (
            <OrderCard
              key={order.id}
              order={order}
              onChange={load}
              onError={setError}
              onNotice={setNotice}
            />
          ))}
        </div>
      )}
    </>
  );
}

function OrderCard({
  order,
  onChange,
  onError,
  onNotice,
}: {
  order: PurchaseOrder;
  onChange: () => void;
  onError: (message: string) => void;
  onNotice: (message: string) => void;
}) {
  const [receiving, setReceiving] = useState(false);
  const [receipts, setReceipts] = useState<Record<number, Partial<Receipt>>>({});

  async function run(action: () => Promise<unknown>) {
    try {
      await action();
      onChange();
    } catch (e) {
      onError((e as Error).message);
    }
  }

  function bookIn() {
    const payload = Object.entries(receipts)
      .filter(([, r]) => r.quantity && r.lot_number && r.expiry_date)
      .map(([lineId, r]) => ({
        line_id: Number(lineId),
        quantity: Number(r.quantity),
        lot_number: r.lot_number as string,
        expiry_date: r.expiry_date as string,
      }));
    if (payload.length === 0) {
      onError("Each line you're booking in needs a quantity, a lot number and an expiry date.");
      return;
    }
    run(async () => {
      const result = await api.receiveOrder(order.id, payload);
      setReceiving(false);
      setReceipts({});
      const released = result.fills_released.length;
      onNotice(
        released > 0
          ? `Stock booked in. ${released} held fill${released === 1 ? "" : "s"} went back into the queue.`
          : "Stock booked in.",
      );
    });
  }

  return (
    <div className="panel">
      <div className="spread">
        <div>
          <h3>
            {order.supplier_name} <span className="muted">#{order.id}</span>
          </h3>
          <div className="muted" style={{ fontSize: 13 }}>
            <span className={`tag ${order.status === "draft" ? "" : "steady"}`}>{order.status}</span>{" "}
            ${order.total_cost.toFixed(2)}
            {order.expected_at && ` · expected ${order.expected_at}`}
          </div>
        </div>
        <div className="actions" style={{ display: "flex", gap: 6 }}>
          {order.status === "draft" && (
            <>
              <button className="primary" onClick={() => run(() => api.submitOrder(order.id))}>
                Submit
              </button>
              <button
                onClick={() => {
                  const reason = window.prompt("Why cancel it?");
                  if (reason) run(() => api.cancelOrder(order.id, reason));
                }}
              >
                Cancel
              </button>
            </>
          )}
          {(order.status === "submitted" || order.status === "partial") && (
            <button className="primary" onClick={() => setReceiving((v) => !v)}>
              {receiving ? "Close" : "Book in delivery"}
            </button>
          )}
          {order.status === "partial" && (
            <button
              onClick={() => {
                const reason = window.prompt("Why is the balance not coming?");
                if (reason) run(() => api.closeOrderShort(order.id, reason));
              }}
            >
              Close short
            </button>
          )}
        </div>
      </div>

      <table style={{ marginTop: 12 }}>
        <thead>
          <tr>
            <th>Item</th>
            <th className="num">Ordered</th>
            <th className="num">Received</th>
            {receiving && (
              <>
                <th className="num">Booking in</th>
                <th>Lot</th>
                <th>Expiry</th>
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {order.lines.map((line: PurchaseOrderLineRow) => (
            <tr key={line.id}>
              <td>
                {line.drug_name} <span className="muted">{line.strength}</span>
              </td>
              <td className="num">{line.quantity_ordered.toLocaleString()}</td>
              <td className="num">{line.quantity_received.toLocaleString()}</td>
              {receiving && (
                <>
                  <td className="num">
                    <input
                      type="number"
                      min={0}
                      max={line.outstanding}
                      placeholder={String(line.outstanding)}
                      onChange={(e) =>
                        setReceipts((c) => ({
                          ...c,
                          [line.id]: { ...c[line.id], quantity: Number(e.target.value) },
                        }))
                      }
                      style={{ width: 80, textAlign: "right" }}
                    />
                  </td>
                  <td>
                    <input
                      placeholder="Lot number"
                      onChange={(e) =>
                        setReceipts((c) => ({
                          ...c,
                          [line.id]: { ...c[line.id], lot_number: e.target.value },
                        }))
                      }
                      style={{ width: 120 }}
                    />
                  </td>
                  <td>
                    <input
                      type="date"
                      onChange={(e) =>
                        setReceipts((c) => ({
                          ...c,
                          [line.id]: { ...c[line.id], expiry_date: e.target.value },
                        }))
                      }
                    />
                  </td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>

      {receiving && (
        <div className="row" style={{ marginTop: 12 }}>
          <button className="primary" onClick={bookIn}>
            Book in
          </button>
          <span className="muted" style={{ fontSize: 13 }}>
            Lot number and expiry come off the box. Both are required — FEFO picking and
            recall matching depend on them.
          </span>
        </div>
      )}
    </div>
  );
}
