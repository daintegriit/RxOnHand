import { useEffect, useState } from "react";

import { api, type Customer } from "../api";

export default function Customers() {
  const [rows, setRows] = useState<Customer[]>([]);
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      api.customers(query).then(setRows).catch((e) => setError((e as Error).message));
    }, 200);
    return () => clearTimeout(timer);
  }, [query]);

  return (
    <>
      <div className="page-head">
        <h1>Customers</h1>
        <input
          placeholder="Search by last name"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{ width: 240 }}
        />
      </div>

      <div className="notice" style={{ marginBottom: 16 }}>
        Opening a record is logged against your account.
      </div>

      {error && <div className="notice critical">{error}</div>}

      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Date of birth</th>
            <th>Phone</th>
            <th>Allergies</th>
            <th>Insurance</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((customer) => (
            <tr key={customer.id}>
              <td>{customer.last_name}, {customer.first_name}</td>
              <td className="mono">{customer.date_of_birth}</td>
              <td className="mono">{customer.phone ?? "—"}</td>
              <td>
                {customer.allergies ? (
                  <span className="tag critical">{customer.allergies}</span>
                ) : (
                  <span className="muted">None recorded</span>
                )}
              </td>
              <td>{customer.insurance_provider ?? <span className="muted">Cash</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
