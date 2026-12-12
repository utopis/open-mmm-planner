import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { Sidebar, type RoutePath } from './components/Sidebar';
import { CurvesPage } from './pages/CurvesPage';
import { DataPage } from './pages/DataPage';
import { DiagnosticsPage } from './pages/DiagnosticsPage';
import { LiftTestsPage } from './pages/LiftTestsPage';
import { OverviewPage } from './pages/OverviewPage';
import { PlannerPage } from './pages/PlannerPage';
import { SettingsPage } from './pages/SettingsPage';
import type { HealthResponse } from './types';

const VALID_ROUTES: RoutePath[] = [
  '/',
  '/mmm/curves',
  '/mmm/plan',
  '/mmm/diagnostics',
  '/lift-tests',
  '/data',
  '/settings',
];

function resolveRoute(pathname: string): RoutePath {
  return VALID_ROUTES.includes(pathname as RoutePath) ? (pathname as RoutePath) : '/';
}

export function App() {
  const [route, setRoute] = useState<RoutePath>(() => resolveRoute(window.location.pathname));
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const [theme, setTheme] = useState<'dark' | 'light'>(() => {
    try {
      const saved = localStorage.getItem('mmm_theme');
      return saved === 'light' ? 'light' : 'dark';
    } catch {
      return 'dark';
    }
  });

  useEffect(() => {
    const html = document.documentElement;
    if (theme === 'light') {
      html.classList.remove('dark');
      html.classList.add('light');
    } else {
      html.classList.remove('light');
      html.classList.add('dark');
    }
    try {
      localStorage.setItem('mmm_theme', theme);
    } catch {
      // ignore storage restrictions
    }
  }, [theme]);

  const loadHealth = useCallback(async () => {
    try {
      const h = await api.health();
      setHealth(h);
      setHealthError(null);
    } catch (e) {
      setHealthError(e instanceof Error ? e.message : 'Unable to reach API server');
    }
  }, []);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth, refreshTick]);

  useEffect(() => {
    const onPop = () => setRoute(resolveRoute(window.location.pathname));
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const navigate = (next: RoutePath) => {
    if (next !== route) {
      window.history.pushState({}, '', next);
      setRoute(next);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  };

  const triggerRefresh = () => setRefreshTick((n) => n + 1);

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-transparent text-obsidian-text">
      <Sidebar
        route={route}
        onNavigate={navigate}
        brandName={health?.brand_name ?? 'Demo Brand'}
        isDemoData={health?.is_demo_data ?? true}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
      />

      <main className="flex-1 min-w-0 w-full px-4 sm:px-6 py-4 sm:py-6 max-w-[1440px] mx-auto">
        {healthError && (
          <div className="mb-4 card p-3 border-rose-500/40 bg-rose-500/10 text-xs text-rose-700 dark:text-rose-300 flex flex-wrap items-center justify-between gap-2">
            <span>Backend connection warning: {healthError}</span>
            <button type="button" onClick={() => void loadHealth()} className="btn-secondary py-1 px-2.5 text-xs">
              Retry
            </button>
          </div>
        )}
        {route === '/' && <OverviewPage key={refreshTick} onRefreshGlobal={triggerRefresh} />}
        {route === '/mmm/curves' && <CurvesPage key={refreshTick} />}
        {route === '/mmm/plan' && <PlannerPage key={refreshTick} />}
        {route === '/mmm/diagnostics' && <DiagnosticsPage key={refreshTick} onRefreshGlobal={triggerRefresh} />}
        {route === '/lift-tests' && <LiftTestsPage key={refreshTick} onRefreshGlobal={triggerRefresh} />}
        {route === '/data' && <DataPage key={refreshTick} onRefreshGlobal={triggerRefresh} />}
        {route === '/settings' && <SettingsPage onRefreshGlobal={triggerRefresh} />}
      </main>
    </div>
  );
}

export default App;
