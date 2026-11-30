"use client";

import { useWebSocket } from "@/hooks/useWebSocket";
import StreetMap         from "@/components/Map/StreetMap";
import IntersectionPanel from "@/components/Panel/IntersectionPanel";
import MetricsPanel      from "@/components/Metrics/MetricsPanel";
import MetricsTimeline   from "@/components/Metrics/MetricsTimeline";
import SimControls       from "@/components/Simulation/SimControls";
import SystemSummary     from "@/components/Simulation/SystemSummary";

export default function Dashboard() {
  useWebSocket();

  return (
    <div className="flex-1 flex overflow-hidden">

      {/* Left Sidebar */}
      <aside
        className="w-64 flex-shrink-0 bg-[#0d1117] border-r border-gray-800
                   flex flex-col overflow-hidden"
      >
        <div className="flex-1 overflow-y-auto p-4 flex flex-col gap-5">
          <SystemSummary />
          <SimControls />
          <div className="border-t border-gray-800" />
          <MetricsPanel />
        </div>
      </aside>

      {/* Map Area — column: map on top, timeline at the bottom */}
      <main className="flex-1 flex flex-col overflow-hidden">
        <div className="flex-1 relative overflow-hidden">
          <StreetMap />
          <IntersectionPanel />
        </div>
        <MetricsTimeline />
      </main>

    </div>
  );
}
