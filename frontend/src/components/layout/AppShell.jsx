import React, { useState, useEffect } from 'react';
import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import { systemApi } from '../../services/api';

export function AppShell() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [backendHealthy, setBackendHealthy] = useState(false);

  // Poll backend health status
  useEffect(() => {
    let isMounted = true;
    async function checkHealth() {
      try {
        const data = await systemApi.getHealth();
        if (isMounted) {
          setBackendHealthy(data.status === 'healthy' || data.database_connected === true);
        }
      } catch (err) {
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
    <div className="min-h-screen bg-surface-950 text-slate-100 flex flex-col">
      {/* Sidebar */}
      <Sidebar
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        backendHealthy={backendHealthy}
      />

      {/* Main Content Area */}
      <div className="lg:pl-64 flex flex-col flex-1 min-h-screen">
        <Topbar
          onOpenSidebar={() => setSidebarOpen(true)}
          backendHealthy={backendHealthy}
        />
        <main className="flex-1 p-4 md:p-6 lg:p-8 max-w-7xl w-full mx-auto space-y-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
