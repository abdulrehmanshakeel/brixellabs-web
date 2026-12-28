import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App.jsx';
import './index.css';
import { initCrashReporting } from './utils/crashReporting';
import { ErrorBoundary } from './components/common/ErrorBoundary';

// Initialize day-one telemetry & global unhandled error interceptors
initCrashReporting();

// Automatically reload once when a new deployment invalidates old lazy-loaded JS chunks
window.addEventListener('vite:preloadError', (event) => {
  event.preventDefault();
  try {
    const key = 'brixel_chunk_reload_ts';
    const last = Number(sessionStorage.getItem(key) || '0');
    const now = Date.now();
    if (now - last > 15000) {
      sessionStorage.setItem(key, String(now));
      window.location.reload();
    }
  } catch {
    window.location.reload();
  }
});

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>,
);
