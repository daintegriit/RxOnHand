import { useCallback, useEffect, useState } from "react";

import { api, type ClinicalCheck, type FillStatus, type QueuedFill, type User } from "../api";

/** Lanes in the order work actually moves, so the board reads left to right. */
const LANES: { key: FillStatus | "on_hold"; title: string; blurb: string; tone?: string }[] = [
  { key: "queued", title: "Waiting", blurb: "Accepted, nothing pulled yet" },
  { key: "in_progress", title: "Being filled", blurb: "Stock coming off the shelf" },
  {
    key: "awaiting_verification",
    title: "Needs a pharmacist",
    blurb: "Pulled, waiting on the final check",
    tone: "attention",
  },
  { key: "ready", title: "Ready for pickup", blurb: "Checked and bagged", tone: "ready" },
];

export default function Queue() {
  const [fills, setFills] = useState<QueuedFill[]>([]);
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(() => {
    api
      .queue()
      .then((data) => setFills(data.fills))
      .catch((e) => setError((e as Error).message));
  }, []);

  useEffect(() => {
    load();
    api.me().then(setUser).catch(() => undefined);
  }, [load]);

  async function act(id: number, run: () => Promise<unknown>) {
    setBusy(id);
    setError(null);
    try {
      await run();
      load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  const isPharmacist = user?.role === "pharmacist" || user?.role === "admin";
  const held = fills.filter((f) => f.status === "on_hold");

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Fill queue</h1>
          <p className="muted" style={{ marginBottom: 0 }}>
            Stock leaves the shelf when it's pulled, and a pharmacist checks every fill before it
            goes out.
          </p>
        </div>
        <button onClick={load}>Refresh</button>
      </div>

      {error && <div className="notice critical" style={{ marginBottom: 16 }}>{error}</div>}

      <div className="lanes">
        {LANES.map((lane) => {
          const rows = fills.filter((f) => f.status === lane.key);
          return (
            <section className={`lane ${lane.tone ?? ""}`} key={lane.key}>
              <header>
                <div>
                  <h2 style={{ fontSize: 15 }}>{lane.title}</h2>
                  <div className="muted" style={{ fontSize: 12 }}>{lane.blurb}</div>
                </div>
                <span className="count">{rows.length}</span>
              </header>

              {rows.length === 0 ? (
                <div className="lane-empty">Nothing here</div>
              ) : (
                rows.map((fill) => (
                  <FillCard
                    key={fill.id}
                    fill={fill}
                    busy={busy === fill.id}
                    isPharmacist={isPharmacist}
                    userId={user?.id ?? null}
                    act={act}
                  />
                ))
              )}
            </section>
          );
        })}
      </div>

      {held.length > 0 && (
        <section style={{ marginTop: 32 }}>
          <h2>On hold</h2>
          <p className="muted">These can't move until something changes — usually stock.</p>
          <div className="stack">
            {held.map((fill) => (
              <div className="fill-card held" key={fill.id}>
                <div className="spread">
                  <div>
                    <h3>
                      {fill.drug_name} <span className="muted">{fill.drug_strength}</span>
                    </h3>
                    <div className="meta">{fill.hold_reason}</div>
                  </div>
                  <div className="actions">
                    <button disabled={busy === fill.id} onClick={() => act(fill.id, () => api.pullFill(fill.id))}>
                      Try again
                    </button>
                    <button
                      disabled={busy === fill.id}
                      onClick={() => act(fill.id, () => api.cancelFill(fill.id, "Cancelled from hold"))}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  );
}

// Only the states that need acting on get a badge. "clear" is silent, because
// a badge on every row is wallpaper.
const ALLERGY_LABEL: Record<QueuedFill["allergy_state"], string | null> = {
  conflict: "Allergy conflict",
  unknown: "Allergy not verified",
  none_on_file: "No allergies on file",
  clear: null,
};

function FillCard({
  fill,
  busy,
  isPharmacist,
  userId,
  act,
}: {
  fill: QueuedFill;
  busy: boolean;
  isPharmacist: boolean;
  userId: number | null;
  act: (id: number, run: () => Promise<unknown>) => void;
}) {
  const partial = fill.quantity_dispensed > 0 && fill.owed > 0;
  const pulledItMyself = fill.filled_by === userId;
  const [checks, setChecks] = useState<ClinicalCheck | null>(null);
  const allergyLabel = ALLERGY_LABEL[fill.allergy_state];

  return (
    <article className={`fill-card ${partial ? "partial" : ""}`}>
      <h3>
        {fill.drug_name} <span className="muted">{fill.drug_strength}</span>
        {fill.controlled_schedule && <> <span className="tag controlled">{fill.controlled_schedule}</span></>}
      </h3>
      <div className="meta">
        {fill.quantity_requested} units
        {partial && ` · ${fill.quantity_dispensed} pulled, ${fill.owed} owed`}
        {!fill.prescription_id && " · walk-in"}
      </div>

      {allergyLabel && (
        <div className={`allergy-flag ${fill.allergy_state}`}>{allergyLabel}</div>
      )}

      {checks && (
        <div className="clinical-panel">
          {checks.data.allergy.conflicts.length > 0 && (
            <>
              <h4>Allergy conflict</h4>
              <ul>
                {checks.data.allergy.conflicts.map((c) => (
                  <li key={c.matched_class}>
                    Recorded allergy to <strong>{c.stated_allergy}</strong>; {c.drug_name} is{" "}
                    {c.matched_class}.
                  </li>
                ))}
              </ul>
            </>
          )}
          {checks.data.allergy.unevaluated.length > 0 && (
            <>
              <h4>Not verified</h4>
              <ul>
                {checks.data.allergy.unevaluated.map((a) => (
                  <li key={a}>
                    &ldquo;{a}&rdquo; — couldn&rsquo;t be matched to a drug class. Check by hand.
                  </li>
                ))}
              </ul>
            </>
          )}
          {checks.data.allergy.conflicts.length === 0 &&
            checks.data.allergy.unevaluated.length === 0 &&
            (checks.data.allergy.on_file === false ? (
              <div>
                No allergies recorded for this patient — so nothing was checked.
                Ask before dispensing.
              </div>
            ) : (
              <div>
                No allergy conflict against this drug&rsquo;s class.
                {(checks.data.allergy.set_aside?.length ?? 0) > 0 && (
                  <>
                    {" "}Set aside as not a drug class:{" "}
                    {checks.data.allergy.set_aside!.join(", ")}.
                  </>
                )}
              </div>
            ))}
          {checks.data.duplicate_therapy.length > 0 && (
            <>
              <h4 style={{ marginTop: 8 }}>Duplicate therapy</h4>
              <ul>
                {checks.data.duplicate_therapy.map((d) => (
                  <li key={d.drug_names.join()}>
                    {d.drug_names.join(" and ")} share {d.shared_classes.join(", ")}. May be
                    intentional.
                  </li>
                ))}
              </ul>
            </>
          )}
          <div className="not-checked">
            Drug interactions are not checked by this system. Verify them separately.
          </div>
        </div>
      )}

      <div className="actions">
        {(fill.status === "queued" || fill.status === "in_progress") && (
          <button className="primary" disabled={busy} onClick={() => act(fill.id, () => api.pullFill(fill.id))}>
            Pull stock
          </button>
        )}

        {fill.status === "awaiting_verification" && !checks && (
          <button
            disabled={busy}
            onClick={() => api.clinicalCheck(fill.id).then(setChecks).catch(() => undefined)}
          >
            Run checks
          </button>
        )}

        {fill.status === "awaiting_verification" &&
          (isPharmacist ? (
            <>
              <button
                className="primary"
                disabled={busy}
                onClick={() => act(fill.id, () => api.verifyFill(fill.id, pulledItMyself))}
                title={pulledItMyself ? "Recorded as a self-check" : undefined}
              >
                {pulledItMyself ? "Verify (self-check)" : "Verify"}
              </button>
              <button
                disabled={busy}
                onClick={() => {
                  const reason = window.prompt("What's wrong with it?");
                  if (reason) act(fill.id, () => api.rejectFill(fill.id, reason));
                }}
              >
                Send back
              </button>
            </>
          ) : (
            <span className="muted" style={{ fontSize: 13 }}>Waiting on a pharmacist</span>
          ))}

        {fill.status === "ready" && (
          <>
            <button className="primary" disabled={busy} onClick={() => act(fill.id, () => api.pickupFill(fill.id))}>
              Hand over
            </button>
            {partial && (
              <button disabled={busy} onClick={() => act(fill.id, () => api.owedFill(fill.id))}>
                Queue the {fill.owed} owed
              </button>
            )}
          </>
        )}

        {fill.status !== "ready" && (
          <button
            disabled={busy}
            onClick={() => {
              const reason = window.prompt("Why is this being cancelled?");
              if (reason) act(fill.id, () => api.cancelFill(fill.id, reason));
            }}
          >
            Cancel
          </button>
        )}
      </div>
    </article>
  );
}
