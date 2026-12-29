import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import { SharedTripPage } from './components/SharedTripPage';
import './index.css';

class AppErrorBoundary extends React.Component<
  { children: React.ReactNode },
  { hasError: boolean }
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  componentDidCatch(error: unknown): void {
    console.error('[Roamly] Rendering error:', error);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen flex-col items-center justify-center bg-paper px-4 text-center text-ink">
          <h1 className="font-display text-3xl font-semibold">Something went wrong</h1>
          <p className="mt-3 max-w-md text-sm leading-relaxed text-muted">
            We couldn&apos;t display this screen. Try reloading, or go back to the home page.
          </p>
          <a
            href="/"
            className="mt-6 inline-flex rounded-full border border-terracotta bg-terracotta px-5 py-2.5 text-xs font-semibold text-cream transition hover:bg-[#8F371A]"
          >
            Go to Roamly
          </a>
        </div>
      );
    }
    return this.props.children;
  }
}

const shareMatch = window.location.pathname.match(/^\/share\/([^/]+)\/?$/);
let sharedToken: string | null = null;
if (shareMatch) {
  try {
    sharedToken = decodeURIComponent(shareMatch[1]);
  } catch {
    // Malformed percent-encoding should render the unavailable state, not crash.
    sharedToken = '';
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <AppErrorBoundary>
      {sharedToken !== null ? <SharedTripPage token={sharedToken} /> : <App />}
    </AppErrorBoundary>
  </React.StrictMode>
);
