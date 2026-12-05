import type { Autonomy } from "./api";

export function Autopilot({ mode }: { mode?: Autonomy["mode"] }) {
  const label = mode === "normal" ? "Autopilot on" : mode === "supervised" ? "Autopilot paused" : "Mode unavailable";
  return <p className="autopilot" data-mode={mode}>
    <span className="autopilot-dot" aria-hidden="true"/>{label}
  </p>;
}
