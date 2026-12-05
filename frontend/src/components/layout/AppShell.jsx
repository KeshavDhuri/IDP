import React, { useState, useEffect, useRef } from 'react';
import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import { systemApi } from '../../services/api';

export function AppShell() {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [backendHealthy, setBackendHealthy] = useState(false);
  const menuButtonRef = useRef(null);

  // Poll backend health status
  useEffect(() => {
    let isMounted = true;
    async function checkHealth() {
      try {
        const data = await systemApi.getHealth();
        if (isMounted) {
          setBackendHealthy(data.status === 'healthy' || data.database_connected === true);
        }
      } catch {
        if (isMounted) {
          setBackendHealthy(false);
        }
      }
    }

    checkHealth();
    const interval = setInterval(checkHealth, 30000);
    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, []);

  return (
    <div className="min-h-screen bg-canvas text-ink flex flex-col">
      {/* Responsive Mobile Navigation Drawer (<lg) */}
      <Sidebar
        isOpen={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        backendHealthy={backendHealthy}
        returnFocusRef={menuButtonRef}
      />

      {/* Compact Horizontal Navigation Bar */}
      <Topbar
        onOpenSidebar={() => setDrawerOpen(true)}
        menuButtonRef={menuButtonRef}
        backendHealthy={backendHealthy}
      />

      {/* Full-width Workspace Content */}
      <main className="flex-1 px-4 py-5 md:px-6 lg:px-8 max-w-[1440px] w-full mx-auto space-y-6">
        <Outlet />
      </main>
    </div>
  );
}
