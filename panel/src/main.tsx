import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './ui';
import { App } from './app/App';
import { Gallery } from './gallery/Gallery';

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
  return route.startsWith('#/gallery') ? <Gallery /> : <App />;
}

document.documentElement.dataset.theme = 'dark'; // the Resolve panel is always dark
const el = document.getElementById('root');
if (el) createRoot(el).render(<StrictMode><Root /></StrictMode>);
