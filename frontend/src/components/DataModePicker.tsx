import { useEffect, useState } from "react";

import type { DataMode } from "../api";

const KEY = "rxonhand_data_mode";

/** Switches the customer lookup between the invented chain and real data.
 *
 *  Not a theme. The two modes show different *facts*, and the difference is
 *  the thing worth demonstrating: everything RxOnHand mode can do that real
 *  mode cannot is a thing that needs data no public source provides.
 *
 *  RxOnHand is the default because it makes no claim about anyone. A viewer who
 *  never finds this control sees an invented pharmacy chain with invented
 *  numbers, which is honest on its own terms.
 */
export function readDataMode(): DataMode {
  try {
    return localStorage.getItem(KEY) === "real" ? "real" : "rxonhand";
  } catch {
    // Private windows and blocked site data both throw here. The default is
    // the safe one, so there is nothing to recover.
    return "rxonhand";
  }
}

export default function DataModePicker({
  mode,
  onChange,
}: {
  mode: DataMode;
  onChange: (mode: DataMode) => void;
}) {
  function pick(next: DataMode) {
    try {
      localStorage.setItem(KEY, next);
    } catch {
      // Not persisting is survivable; not switching is not.
    }
    onChange(next);
  }

  return (
    <div className="mode-picker" role="group" aria-label="Data source">
      <button
        className={mode === "rxonhand" ? "active" : ""}
        onClick={() => pick("rxonhand")}
        aria-pressed={mode === "rxonhand"}
      >
        RxOnHand demo
      </button>
      <button
        className={mode === "real" ? "active" : ""}
        onClick={() => pick("real")}
        aria-pressed={mode === "real"}
      >
        Real data
      </button>
    </div>
  );
}

/** Keeps a mode in state and in localStorage together. */
export function useDataMode(): [DataMode, (mode: DataMode) => void] {
  const [mode, setMode] = useState<DataMode>("rxonhand");
  useEffect(() => setMode(readDataMode()), []);
  return [mode, setMode];
}
