import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './ui';
import { App } from './app/App';
import { Gallery } from './gallery/Gallery';
import { installTauriHost } from './api/tauriHost';

installTauriHost();

function useHashRoute(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return hash;
}

function Root() {
  const route = useHashRoute();
  if (route.startsWith('#/gallery')) return <Gallery />;
  return <App />;
}

const el = document.getElementById('root');
if (el) createRoot(el).render(<StrictMode><Root /></StrictMode>);
