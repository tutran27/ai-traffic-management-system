"use client";

import { useEffect, useState } from "react";
import { useSimulation } from "@/hooks/useSimulation";
import { useTrafficStore } from "@/store/trafficStore";
import {
  COMBINED_RAMP_OPTIONS,
  POLICY_LABELS,
  policiesForNetwork,
} from "@/lib/policies";
import {
  CarsField,
  DominantField,
  ProfileField,
} from "./Fields";
import type {
  DemandProfile,
  DominantDirection,
  PolicyType,
} from "@/lib/types";

const LABEL = "text-[9px] text-gray-600 uppercase tracking-widest";

function ToggleBtn({
  active,
  disabled,
  onClick,
  children,
}: {
  active: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={`flex-1 py-1.5 text-xs rounded-md border transition-colors font-medium disabled:opacity-40 ${
        active
          ? "bg-indigo-900 border-indigo-600 text-indigo-200"
          : "bg-[#1f2937] border-gray-700 text-gray-400 hover:text-gray-200"
      }`}
    >
      {children}
    </button>
  );
}

export default function SimControls() {
  const { startSimulation, stopSimulation, pauseSimulation, resumeSimulation, loading, error } =
    useSimulation();
  const status      = useTrafficStore((s) => s.status);
  const network     = useTrafficStore((s) => s.network);
  const setNetwork  = useTrafficStore((s) => s.setNetwork);

  const [policy,    setPolicy]    = useState<PolicyType>("actuated");
  const [rampPolicy, setRampPolicy] = useState<PolicyType>("ramp_alinea");
  const [profile,   setProfile]   = useState<DemandProfile>("balanced");
  const [dominant,  setDominant]  = useState<DominantDirection>("EW");
  const [cars,      setCars]      = useState<number>(5500);
  const [gui,       setGui]       = useState<boolean>(false);

  const isHighway  = network === "highway_metered";
  const isCombined = network === "combined";

  useEffect(() => {
    const valid = policiesForNetwork[network] ?? policiesForNetwork.arterial;
    if (!valid.includes(policy)) {
      setPolicy(valid[valid.length - 1]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [network]);

  const isIdle = status === "idle" || status === "stopped";

  const setLastStartedConfig = useTrafficStore((s) => s.setLastStartedConfig);

  const handleStart = () => {
    const cfg = {
      mode: "sumo" as const,
      network_type: network,
      policy_type: policy,
      demand_profile: profile,
      dominant_direction: dominant,
      total_vehicles: cars,
      gui,
      ...(isCombined ? { ramp_policy_type: rampPolicy } : {}),
    };
    setLastStartedConfig(cfg);
    startSimulation(cfg);
  };

  const lastStartedConfig = useTrafficStore((s) => s.lastStartedConfig);
  const canQuickRestart = lastStartedConfig != null && status === "stopped";
  const handleQuickRestart = () => {
    if (!lastStartedConfig) return;
    startSimulation(lastStartedConfig);
  };

  const policyLabel = {
    actuated:    "Adaptive",
    fixed_time:  "Fixed Time",
    ramp_binary: "Ramp · Binary",
    ramp_alinea: "Ramp · ALINEA",
  }[policy];
  const profileLabel = profile.charAt(0).toUpperCase() + profile.slice(1);

  return (
    <div className="flex flex-col gap-3">
      <div className="text-[9px] text-gray-600 uppercase tracking-widest">Simulation</div>

      {isIdle ? (
        <>
          {/* Network toggle */}
          <div>
            <div className={LABEL}>Network</div>
            <div className="flex gap-1.5 mt-1">
              <ToggleBtn active={network === "arterial"} onClick={() => setNetwork("arterial")}>
                Arterial
              </ToggleBtn>
              <ToggleBtn active={network === "highway_metered"} onClick={() => setNetwork("highway_metered")}>
                Highway
              </ToggleBtn>
              <ToggleBtn active={network === "combined"} onClick={() => setNetwork("combined")}>
                Combined
              </ToggleBtn>
            </div>
            {isCombined && (
              <p className="text-[9px] text-gray-600 mt-1">
                Highway + 3×2 grid: freeway exits feed into signalized city streets.
              </p>
            )}
          </div>

          {/* Policy picker. On combined we show TWO pickers — one
              per controller family. On other networks just one. */}
          <div>
            <div className={LABEL}>
              {isCombined ? "Arterial policy" : "Policy"}
            </div>
            <div className="flex gap-1.5 mt-1 flex-wrap">
              {(policiesForNetwork[network] ?? []).map((pt) => (
                <ToggleBtn key={pt} active={policy === pt} onClick={() => setPolicy(pt)}>
                  {POLICY_LABELS[pt]}
                </ToggleBtn>
              ))}
            </div>
            {isHighway && (
              <p className="text-[9px] text-gray-600 mt-1">
                Binary: speed-threshold v0. ALINEA: occupancy-feedback law.
              </p>
            )}
          </div>

          {/* Second picker — ramp meters, only on combined. */}
          {isCombined && (
            <div>
              <div className={LABEL}>Ramp meter policy</div>
              <div className="flex gap-1.5 mt-1 flex-wrap">
                {COMBINED_RAMP_OPTIONS.map((pt) => (
                  <ToggleBtn
                    key={pt}
                    active={rampPolicy === pt}
                    onClick={() => setRampPolicy(pt)}
                  >
                    {pt === "fixed_time" ? "No metering" : POLICY_LABELS[pt]}
                  </ToggleBtn>
                ))}
              </div>
              <p className="text-[9px] text-gray-600 mt-1">
                Arterial signals + ramp meters run independently in tandem.
              </p>
            </div>
          )}

          {/* Profile + dominant only meaningful for arterial */}
          {network === "arterial" && (
            <>
              <ProfileField value={profile} onChange={setProfile} />
              {profile === "asym" && <DominantField value={dominant} onChange={setDominant} />}
            </>
          )}
          <CarsField value={cars} onChange={setCars} />

          <label className="flex items-center gap-2 text-xs text-gray-400 cursor-pointer">
            <input
              type="checkbox"
              checked={gui}
              onChange={(e) => setGui(e.target.checked)}
              className="accent-blue-500"
            />
            Open SUMO window
          </label>

          <div className="flex gap-1.5">
            <button
              onClick={handleStart}
              disabled={loading}
              className="flex-1 bg-[#14532d] hover:bg-green-800 border border-green-900 text-green-300
                         rounded-md py-2 text-sm font-semibold disabled:opacity-50 transition-colors"
            >
              {loading ? "Starting…" : "▶ Start"}
            </button>
            {/* Quick-restart — only after a previous successful run, only
                when we're stopped. One click re-launches with the exact
                same config used last time. */}
            {canQuickRestart && (
              <button
                onClick={handleQuickRestart}
                disabled={loading}
                title="Re-run with the same config"
                className="bg-[#1e3a5f] hover:bg-blue-900 border border-blue-900 text-blue-300
                           rounded-md px-3 py-2 text-sm font-semibold disabled:opacity-50 transition-colors"
              >
                ↻
              </button>
            )}
          </div>
        </>
      ) : (
        <>
          {/* Running summary */}
          <div className="bg-[#1f2937] rounded-md px-3 py-2 flex items-center gap-2">
            <div className={`w-2 h-2 rounded-full flex-shrink-0 ${
              status === "running" ? "bg-green-500" : "bg-yellow-500"
            }`} />
            <span className="text-xs text-gray-400">
              {policyLabel} · {profileLabel}
            </span>
          </div>

          <div className="flex gap-1.5">
            {status === "running" ? (
              <button
                onClick={pauseSimulation}
                className="flex-1 bg-[#1f2937] hover:bg-yellow-900 border border-gray-700
                           text-yellow-300 rounded-md py-2 text-xs font-semibold transition-colors"
              >
                ⏸ Pause
              </button>
            ) : (
              <button
                onClick={resumeSimulation}
                className="flex-1 bg-[#1f2937] hover:bg-blue-900 border border-gray-700
                           text-blue-300 rounded-md py-2 text-xs font-semibold transition-colors"
              >
                ▶ Resume
              </button>
            )}
            <button
              onClick={stopSimulation}
              disabled={loading}
              className="flex-1 bg-[#450a0a] hover:bg-red-900 border border-red-900
                         text-red-300 rounded-md py-2 text-xs font-semibold
                         disabled:opacity-50 transition-colors"
            >
              ■ Stop
            </button>
          </div>
        </>
      )}

      {error && <p className="text-[11px] text-red-400">{error}</p>}
    </div>
  );
}
