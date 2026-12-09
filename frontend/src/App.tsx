import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";

import { api, getStore, hasToken, setStore, signOut, type Store, type User } from "./api";
import Alerts from "./pages/Alerts";
import Customers from "./pages/Customers";
import DrugDetail from "./pages/DrugDetail";
import FindPharmacy from "./pages/FindPharmacy";
import Inventory from "./pages/Inventory";
import Login from "./pages/Login";
import Ordering from "./pages/Ordering";
import Queue from "./pages/Queue";
import Runway from "./pages/Runway";

export default function App() {
  return (
    <Routes>
      {/* The customer lookup is the front door and needs no account. */}
      <Route path="/" element={<FindPharmacy />} />
      <Route path="/staff/login" element={<Login />} />
      <Route path="/staff/*" element={<StaffShell />} />
    </Routes>
  );
}

function StaffShell() {
  const navigate = useNavigate();
  const [user, setUser] = useState<User | null>(null);
  const [stores, setStores] = useState<Store[]>([]);
  const [storeId, setStoreId] = useState<number | null>(getStore());

  useEffect(() => {
    if (!hasToken()) return;
    api
      .me()
      .then((me) => {
        setUser(me);
        if (!getStore() && me.store_id) {
          setStore(me.store_id);
          setStoreId(me.store_id);
        }
      })
      .catch(() => navigate("/staff/login"));
    api.stores().then(setStores).catch(() => undefined);
  }, [navigate]);

  if (!hasToken()) return <Navigate to="/staff/login" replace />;

  function changeStore(value: string) {
    const id = Number(value);
    setStore(id);
    setStoreId(id);
    window.location.reload(); // every page is scoped to a store; refetch them all
  }

  function handleSignOut() {
    signOut();            // clears both tokens
    setStore(null);
    navigate("/staff/login");
  }

  return (
    <div className="shell">
      <aside className="rail">
        <div className="wordmark">
          Rx<span>Pulse</span>
        </div>
        <nav>
          <NavLink to="/staff" end>Runway</NavLink>
          <NavLink to="/staff/queue">Fill queue</NavLink>
          <NavLink to="/staff/inventory">Inventory</NavLink>
          <NavLink to="/staff/ordering">Ordering</NavLink>
          <NavLink to="/staff/alerts">Alerts</NavLink>
          <NavLink to="/staff/customers">Customers</NavLink>
          <NavLink to="/">Customer lookup</NavLink>
        </nav>
        <footer className="stack">
          {stores.length > 0 && (
            <label className="stack" style={{ gap: 4 }}>
              <span>Viewing</span>
              <select value={storeId ?? ""} onChange={(e) => changeStore(e.target.value)}>
                {stores.map((store) => (
                  <option key={store.id} value={store.id}>
                    {store.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {user && (
            <div>
              {user.full_name}
              <br />
              <span className="muted">{user.role}</span>
            </div>
          )}
          <button onClick={handleSignOut}>Sign out</button>
        </footer>
      </aside>
      <main className="main">
        <Routes>
          <Route index element={<Runway />} />
          <Route path="queue" element={<Queue />} />
          <Route path="ordering" element={<Ordering />} />
          <Route path="inventory" element={<Inventory />} />
          <Route path="inventory/:drugId" element={<DrugDetail />} />
          <Route path="alerts" element={<Alerts />} />
          <Route path="customers" element={<Customers />} />
        </Routes>
      </main>
    </div>
  );
}
