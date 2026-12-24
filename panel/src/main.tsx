import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './ui';
import { App } from './app/App';
import { Gallery } from './gallery/Gallery';
import { applyTheme } from './app/theme';
import { MenuBarApp } from './menubar/MenuBar';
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
  // The menu-bar app (#/menubar popover, #/window) follows the Mac's appearance; the Resolve panel is dark.
  const appMode = route.startsWith('#/menubar') || route.startsWith('#/window');
  useEffect(() => applyTheme(appMode ? 'system' : 'dark'), [appMode]);
  if (route.startsWith('#/gallery')) return <Gallery />;
  if (route.startsWith('#/menubar')) return <MenuBarApp />;
  return <App />;
}

const el = document.getElementById('root');
if (el) createRoot(el).render(<StrictMode><Root /></StrictMode>);
