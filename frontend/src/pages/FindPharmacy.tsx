import { useState } from "react";
import { Link } from "react-router-dom";

import { publicApi, type AvailabilityResponse, type PublicDrug } from "../api";
import DataModePicker, { useDataMode } from "../components/DataModePicker";
import ThemePicker from "../components/ThemePicker";

const AVAILABILITY_TEXT: Record<string, string> = {
  in_stock: "In stock",
  limited: "Limited stock",
  out_of_stock: "Not in stock",
  call_store: "Call to check",
  unpublished: "Not published",
};

export default function FindPharmacy() {
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<PublicDrug[]>([]);
  const [result, setResult] = useState<AvailabilityResponse | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [coords, setCoords] = useState<{ lat: number; lon: number } | null>(null);
  const [lastDrug, setLastDrug] = useState<PublicDrug | null>(null);
  const [dataMode, setDataMode] = useDataMode();

  async function search() {
    setResult(null);
    setStatus(null);
    try {
      const found = await publicApi.searchDrugs(query.trim());
      setMatches(found);
      if (found.length === 0) setStatus("No medication matches that name. Try the generic name.");
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  function locate(): Promise<{ lat: number; lon: number }> {
    if (coords) return Promise.resolve(coords);
    return new Promise((resolve, reject) => {
      if (!navigator.geolocation) {
        reject(new Error("This browser can't share a location. Call a branch directly."));
        return;
      }
      navigator.geolocation.getCurrentPosition(
        (position) => {
          const next = { lat: position.coords.latitude, lon: position.coords.longitude };
          setCoords(next);
          resolve(next);
        },
        () => reject(new Error("Location is off, so we can't sort by distance. Turn it on and retry.")),
        { timeout: 8000 },
      );
    });
  }

  async function check(drug: PublicDrug, radius = 50) {
    setStatus("Finding nearby pharmacies.");
    setLastDrug(drug);
    try {
      const where = await locate();
      const availability = await publicApi.availability(
        drug.drug_id, where.lat, where.lon, radius, dataMode,
      );
      setResult(availability);
      setMatches([]);
      setStatus(null);
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  return (
    <div className="finder">
      <div className="finder-head">
        <div className="wordmark">Rx<span>Pulse</span></div>
        <div className="row" style={{ gap: 16 }}>
          <DataModePicker
            mode={dataMode}
            onChange={(next) => {
              setDataMode(next);
              // The result on screen was built under the old mode. Clearing it
              // is the point: leaving it up with the new label above it is
              // exactly the mislabelling this control exists to prevent.
              setResult(null);
            }}
          />
          <ThemePicker compact />
          <Link to="/staff/login" className="muted" style={{ fontSize: 14 }}>Staff sign in</Link>
        </div>
      </div>

      <h1>Find a medication near you</h1>
      <p className="lede">
        {dataMode === "real" ? (
          <>
            Real pharmacies from the federal registry, with what the drug costs pharmacies
            nationally. Availability isn&rsquo;t shown, because nobody publishes it.
          </>
        ) : (
          <>See which of our pharmacies has it today and what it costs, before you drive over.</>
        )}
      </p>

      <div className="search">
        <input
          placeholder="Medication name, brand or generic"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && query.trim().length > 1 && search()}
          aria-label="Medication name"
        />
        <button className="primary" onClick={search} disabled={query.trim().length < 2}>
          Search
        </button>
      </div>

      {status && <div className="notice">{status}</div>}

      {matches.length > 0 && (
        <div className="stack">
          {matches.map((drug) => (
            <button className="suggestion" key={drug.drug_id} onClick={() => check(drug)}>
              <span>
                <strong>{drug.name}</strong> <span className="muted">{drug.strength} {drug.form}</span>
                <br />
                <span className="muted" style={{ fontSize: 13 }}>
                  {drug.generic_name}
                  {drug.brand_names && ` · sold as ${drug.brand_names}`}
                </span>
              </span>
              <span className="muted" style={{ fontSize: 13 }}>
                {drug.prescription_required ? "Prescription required" : "Over the counter"}
              </span>
            </button>
          ))}
        </div>
      )}

      {result && (
        <div>
          <div className="result-head">
            <h2>
              {result.drug.name} <span className="muted">{result.drug.strength}</span>
            </h2>
            {result.drug.brand_names && (
              <div className="muted" style={{ fontSize: 14, marginTop: 2 }}>
                {result.drug.generic_name} · sold as {result.drug.brand_names}
              </div>
            )}
          </div>
          {result.data_mode === "real" ? (
            <>
              <div className="notice" style={{ marginTop: 12 }}>
                These are real pharmacies, from the federal NPPES registry. No pharmacy
                publishes live stock, so this cannot tell you whether they have it — call
                before you go.
              </div>
              {result.acquisition_cost ? (
                <p className="cost-line">
                  Pharmacies pay an average of{" "}
                  <strong>
                    ${result.acquisition_cost.per_unit.toFixed(4)} per{" "}
                    {result.acquisition_cost.pricing_unit}
                  </strong>{" "}
                  for this. <span className="muted">{result.acquisition_cost.basis}</span>{" "}
                  <span className="muted">
                    {result.acquisition_cost.source}, week of {result.acquisition_cost.effective}.
                  </span>
                </p>
              ) : (
                <p className="muted">
                  CMS publishes no acquisition cost for this product, so no price is shown.
                </p>
              )}
            </>
          ) : result.drug.controlled ? (
            <div className="notice critical" style={{ marginTop: 12 }}>
              We don't publish stock levels for controlled medications. Call a branch below and the
              pharmacist can check for you.
            </div>
          ) : result.nearest_in_stock ? (
            <p>
              Closest branch with it in stock: <strong>{result.nearest_in_stock.name}</strong>,{" "}
              {result.nearest_in_stock.distance_miles} miles away.
            </p>
          ) : (
            <>
              <p>
                No branch within {result.searched_radius_miles} miles has it on the shelf right
                now. Any of them can order it in — usually a few days.
              </p>
              {result.searched_radius_miles < 200 && lastDrug && (
                <button onClick={() => check(lastDrug, 200)}>Look further afield</button>
              )}
            </>
          )}

          {result.data_mode === "real" && result.stores.length === 0 && (
            <p>
              No pharmacies from the federal registry within{" "}
              {result.searched_radius_miles} miles.
              {result.demo_stores_hidden > 0 && (
                <>
                  {" "}
                  {result.demo_stores_hidden} demo{" "}
                  {result.demo_stores_hidden === 1 ? "branch is" : "branches are"} nearby,
                  hidden here because {result.demo_stores_hidden === 1 ? "it is" : "they are"}{" "}
                  invented. Switch to RxPulse demo to see {result.demo_stores_hidden === 1 ? "it" : "them"}.
                </>
              )}
            </p>
          )}

          {result.stores.map((store) => {
            const isNearest = result.nearest_in_stock?.store_id === store.store_id;
            return (
              <div className={`store-result${isNearest ? " nearest" : ""}`} key={store.store_id}>
                <div>
                  {isNearest && <div className="nearest-flag">Closest with it in stock</div>}
                  <h3>{store.name}</h3>
                  <div className="addr">{store.address}</div>
                  <div className="dist">
                    {store.distance_miles} mi away
                    {store.hours && ` · ${store.hours}`}
                    {store.phone && ` · ${store.phone}`}
                  </div>
                </div>
                <div>
                  <div className={`avail ${store.availability}`}>
                    {AVAILABILITY_TEXT[store.availability]}
                  </div>
                  {/* No per-store price in real mode. The acquisition cost is a
                      national figure and belongs above the list, not on a card
                      where it would read as this pharmacy's price. */}
                  {store.price !== undefined ? (
                    <>
                      <div className="price">${store.price.toFixed(2)}</div>
                      <div className="price-note">per unit, cash price</div>
                    </>
                  ) : (
                    store.phone && (
                      <a className="call-link" href={`tel:${store.phone}`}>
                        Call to check
                      </a>
                    )
                  )}
                </div>
              </div>
            );
          })}

          <p className="disclaimer">{result.disclaimer}</p>
        </div>
      )}
    </div>
  );
}
