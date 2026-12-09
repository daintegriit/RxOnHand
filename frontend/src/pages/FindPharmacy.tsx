import { useState } from "react";
import { Link } from "react-router-dom";

import { publicApi, type AvailabilityResponse, type PublicDrug } from "../api";

const AVAILABILITY_TEXT: Record<string, string> = {
  in_stock: "In stock",
  limited: "Limited stock",
  out_of_stock: "Not in stock",
  call_store: "Call to check",
};

export default function FindPharmacy() {
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<PublicDrug[]>([]);
  const [result, setResult] = useState<AvailabilityResponse | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [coords, setCoords] = useState<{ lat: number; lon: number } | null>(null);
  const [lastDrug, setLastDrug] = useState<PublicDrug | null>(null);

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
      const availability = await publicApi.availability(drug.drug_id, where.lat, where.lon, radius);
      setResult(availability);
      setMatches([]);
      setStatus(null);
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  return (
    <div className="finder">
      <div className="spread" style={{ alignItems: "center" }}>
        <div className="wordmark">Rx<span>Pulse</span></div>
        <Link to="/staff/login" className="muted" style={{ fontSize: 14 }}>Staff sign in</Link>
      </div>

      <h1 style={{ marginTop: 48 }}>Find a medication near you</h1>
      <p className="muted">
        Check which of our pharmacies has an item today and what it costs before you drive over.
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
        <div style={{ marginTop: 32 }}>
          <h2>
            {result.drug.name} {result.drug.strength}
          </h2>
          {result.drug.controlled ? (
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

          {result.stores.map((store) => (
            <div className="store-result" key={store.store_id}>
              <div>
                <strong>{store.name}</strong>
                <div className="muted" style={{ fontSize: 14 }}>{store.address}</div>
                <div className="dist">
                  {store.distance_miles} mi · {store.hours}
                  {store.phone && ` · ${store.phone}`}
                </div>
              </div>
              <div>
                <div className={`avail ${store.availability}`}>
                  {AVAILABILITY_TEXT[store.availability]}
                </div>
                <div className="price">${store.price.toFixed(2)}</div>
                <div className="muted" style={{ fontSize: 12, textAlign: "right" }}>per unit, cash</div>
              </div>
            </div>
          ))}

          <p className="muted" style={{ fontSize: 13, marginTop: 16 }}>{result.disclaimer}</p>
        </div>
      )}
    </div>
  );
}
