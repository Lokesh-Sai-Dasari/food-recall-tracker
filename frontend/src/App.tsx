import { useEffect, useState } from "react";
import DashboardPage from "./pages/DashboardPage";
import SearchPage from "./pages/SearchPage";
import WatchlistPage from "./pages/WatchlistPage";

const PAGES = [
  { hash: "#/search", label: "Search", element: <SearchPage /> },
  { hash: "#/dashboard", label: "Dashboard", element: <DashboardPage /> },
  { hash: "#/watchlist", label: "Watchlist", element: <WatchlistPage /> },
];

/** The page is chosen by the part of the address after "#", so no router library is needed. */
export default function App() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const onChange = () => setHash(window.location.hash);
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  const current = PAGES.find((page) => page.hash === hash) ?? PAGES[0];

  return (
    <>
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="site-header">
        <span className="site-title">Food Recall Tracker</span>
        <nav aria-label="Pages">
          {PAGES.map((page) => (
            <a key={page.hash} href={page.hash} aria-current={page === current ? "page" : undefined}>
              {page.label}
            </a>
          ))}
        </nav>
      </header>
      <main id="main">{current.element}</main>
      <footer className="site-footer">
        Data: openFDA food enforcement reports. Not for medical decisions; check the FDA notice before acting.
      </footer>
    </>
  );
}
