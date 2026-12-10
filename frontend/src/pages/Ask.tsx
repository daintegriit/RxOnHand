import { useEffect, useMemo, useState } from "react";

import {
  ApiError,
  api,
  type AssistantQuery,
  type AssistantResult,
  type AssistantRun,
} from "../api";

/** Ask the pharmacy.
 *
 *  Two ways in, and the second one is not a fallback bolted on afterwards: the
 *  query list is what the assistant actually is, and the question box is a
 *  convenience over it. With no model configured the box goes away and the
 *  list stays, which is why the list is rendered first and always.
 *
 *  The one thing this screen must never do is let prose stand in for the data.
 *  Every answer shows the queries it ran and the rows they returned, and for a
 *  patient query it shows the rows with no prose at all, labelled where the
 *  rows are rather than in a footnote nobody reads.
 */
export default function Ask() {
  const [queries, setQueries] = useState<AssistantQuery[]>([]);
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AssistantResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [plannerOff, setPlannerOff] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [params, setParams] = useState<Record<string, Record<string, string>>>({});

  useEffect(() => {
    api
      .assistantQueries()
      .then((r) => {
        setQueries(r.queries);
        // Learned up front rather than by letting someone type a question and
        // handing them a failure for it.
        if (!r.planner_available) {
          setPlannerOff(
            "No model is configured, so plain-language questions are off.",
          );
        }
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const examples = useMemo(
    () => queries.flatMap((q) => q.examples).slice(0, 4),
    [queries],
  );

  async function ask(e: React.FormEvent) {
    e.preventDefault();
    if (!question.trim() || busy) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await api.ask(question));
      setPlannerOff(null);
    } catch (e) {
      // A 503 here means no model is configured, which is a different thing
      // from a broken request: the queries below still work. Say which it is.
      if (e instanceof ApiError && e.status === 503) {
        const detail = e.detail as { error?: string; queries?: AssistantQuery[] };
        setPlannerOff(detail.error ?? e.message);
        if (detail.queries) setQueries(detail.queries);
      } else {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      setBusy(false);
    }
  }

  async function runDirect(query: AssistantQuery) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const supplied = params[query.name] ?? {};
      const coerced: Record<string, string | number> = {};
      for (const param of query.parameters) {
        const raw = supplied[param.name];
        if (raw === undefined || raw === "") continue;
        coerced[param.name] = param.type === "integer" ? Number(raw) : raw;
      }
      setResult(await api.runAssistantQuery(query.name, coerced));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  function setParam(query: string, name: string, value: string) {
    setParams((prev) => ({ ...prev, [query]: { ...(prev[query] ?? {}), [name]: value } }));
  }

  return (
    <>
      {/* Title and blurb go in one block, the way every other page's head is
          built. Left as two siblings they became the two ends of a
          space-between row, which flung the description across the top right. */}
      <header className="page-head">
        <div>
          <h1>Ask the pharmacy</h1>
          <p className="muted" style={{ marginBottom: 0 }}>
            Questions are answered by running one of the queries below. Nothing here
            writes, and nothing sends a patient&rsquo;s records to a model.
          </p>
        </div>
      </header>

      {!plannerOff && (
        <form className="ask-box" onSubmit={ask}>
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="do we have amoxicillin?"
            maxLength={500}
            aria-label="Your question"
          />
          <button type="submit" disabled={busy || !question.trim()}>
            {busy ? "Asking…" : "Ask"}
          </button>
        </form>
      )}

      {!plannerOff && examples.length > 0 && !result && (
        <div className="ask-examples">
          {examples.map((example) => (
            <button key={example} className="chip" onClick={() => setQuestion(example)}>
              {example}
            </button>
          ))}
        </div>
      )}

      {plannerOff && (
        <div className="notice">
          {plannerOff} The queries below are unaffected — they never needed a model.
        </div>
      )}

      {error && <div className="notice critical">{error}</div>}

      {result && <Answer result={result} />}

      <section className="stack" style={{ marginTop: "calc(var(--space) * 4)" }}>
        <h2>Ask directly</h2>
        <p className="muted">
          The same queries, by name. This is what the question box is choosing between.
        </p>
        <div className="query-grid">
          {queries.map((query) => (
            <article key={query.name} className="query-card">
              <h4>
                {query.description}
                {query.touches_patient_data && <span className="tag phi">Patient data</span>}
              </h4>
              {query.parameters
                .filter((p) => p.name !== "limit")
                .map((param) => (
                  <label key={param.name} className="stack" style={{ gap: 3 }}>
                    <span className="muted">
                      {param.name.replace(/_/g, " ")}
                      {param.required ? "" : " (optional)"}
                    </span>
                    <input
                      value={params[query.name]?.[param.name] ?? ""}
                      onChange={(e) => setParam(query.name, param.name, e.target.value)}
                      placeholder={param.description}
                      inputMode={param.type === "integer" ? "numeric" : "text"}
                    />
                  </label>
                ))}
              <button onClick={() => runDirect(query)} disabled={busy}>
                Run
              </button>
            </article>
          ))}
        </div>
      </section>
    </>
  );
}

function Answer({ result }: { result: AssistantResult }) {
  const { answer, refused, queries_run, planner_used } = result.data;

  return (
    <section className="answer stack">
      {refused && <div className="notice critical">{refused}</div>}

      {answer && (
        <div className="answer-prose">
          <p>{answer}</p>
          <span className="muted">
            Written from the rows below. Check it against them before acting on it.
          </span>
        </div>
      )}

      {!answer && !refused && queries_run.length > 0 && (
        <div className="muted">
          {queries_run.some((q) => q.contains_patient_data)
            ? "No summary, by design — patient records are not sent to a model. Read the rows."
            : planner_used
              ? "No summary was written. The rows are below."
              : "Results below."}
        </div>
      )}

      {queries_run.map((run) => (
        <QueryRows key={`${run.query}-${JSON.stringify(run.params)}`} run={run} />
      ))}

      {result.notes.length > 0 && (
        <ul className="notes">
          {result.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

function QueryRows({ run }: { run: AssistantRun }) {
  const columns = run.rows.length > 0 ? Object.keys(run.rows[0]) : [];

  return (
    <div className="query-result">
      <div className="query-result-head">
        <strong>{run.description}</strong>
        {run.contains_patient_data && (
          <span className="tag phi" title="These rows were returned to you and not to the model.">
            Not shown to the model
          </span>
        )}
        {run.truncated && <span className="tag">Cut off at the row limit</span>}
        <span className="muted">
          {run.row_count} {run.row_count === 1 ? "row" : "rows"}
        </span>
      </div>

      {run.rows.length === 0 ? (
        <div className="muted">Nothing matched.</div>
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {columns.map((column) => (
                  <th key={column}>{column.replace(/_/g, " ")}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {run.rows.map((row, index) => (
                <tr key={index}>
                  {columns.map((column) => (
                    <td key={column}>{formatCell(row[column])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const ISO_DATETIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/;

function formatCell(value: unknown) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "yes" : "no";
  // The API returns timestamps as ISO strings, microseconds and all. Printed
  // raw they are the widest column in the table and the hardest to read, in a
  // table whose only job is to be read against a sentence.
  if (typeof value === "string" && ISO_DATETIME.test(value)) {
    const when = new Date(value);
    if (!Number.isNaN(when.getTime())) {
      return when.toLocaleString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      });
    }
  }
  return String(value);
}
