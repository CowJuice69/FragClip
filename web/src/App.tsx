import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router-dom';
import { ConnectionBanner, OfflinePanel, Spinner } from './components/Feedback';
import { Footer } from './components/Footer';
import { Header } from './components/Header';
import { BoltIcon } from './components/Icons';
import { UpdateBanner } from './components/UpdateBanner';
import { AppProvider, useApp } from './context/AppContext';
import { ToastProvider } from './context/ToastContext';
import { UpdateProvider } from './context/UpdateContext';
import { EffectsPage } from './pages/EffectsPage';
import { LibraryPage } from './pages/LibraryPage';
import { MatchesPage } from './pages/MatchesPage';
import { QueuePage } from './pages/QueuePage';
import { SettingsPage } from './pages/SettingsPage';

const OFFLINE_FALLBACK =
  'Check that the FragClip backend is running at http://127.0.0.1:8765 and try again.';

function NotFound() {
  return (
    <div className="page-scroll">
      <div className="boot-error">
        <div className="feedback-panel">
          <div className="feedback-ic">
            <BoltIcon size={26} />
          </div>
          <h2>Page not found</h2>
          <p>The address you opened does not exist in FragClip.</p>
          <Link to="/partidas" className="btn primary feedback-btn">
            Go to Matches
          </Link>
        </div>
      </div>
    </div>
  );
}

function Shell() {
  const { bootState, bootError, retryBoot, connectionLost, refreshAll } = useApp();

  return (
    <div className="app">
      <Header />
      {bootState === 'ready' && connectionLost ? <ConnectionBanner onRetry={() => void refreshAll()} /> : null}
      {bootState === 'ready' ? <UpdateBanner /> : null}

      <main className="page">
        {bootState === 'loading' ? (
          <div className="boot-splash" role="status" aria-live="polite">
            <div className="mark big">
              <BoltIcon size={26} />
            </div>
            <Spinner size={20} />
            <span>Loading FragClip…</span>
          </div>
        ) : bootState === 'error' ? (
          <div className="boot-error">
            <OfflinePanel message={bootError ?? OFFLINE_FALLBACK} onRetry={retryBoot} />
          </div>
        ) : (
          <Routes>
            <Route path="/" element={<Navigate to="/partidas" replace />} />
            <Route path="/partidas" element={<MatchesPage />} />
            <Route path="/partidas/:id" element={<MatchesPage />} />
            <Route path="/biblioteca" element={<LibraryPage />} />
            <Route path="/fila" element={<QueuePage />} />
            <Route path="/efeitos" element={<EffectsPage />} />
            <Route path="/ajustes" element={<SettingsPage />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        )}
      </main>

      <Footer />
    </div>
  );
}

export default function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <UpdateProvider>
          <AppProvider>
            <Shell />
          </AppProvider>
        </UpdateProvider>
      </BrowserRouter>
    </ToastProvider>
  );
}
