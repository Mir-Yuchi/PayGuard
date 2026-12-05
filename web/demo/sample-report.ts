import type { Evaluation } from "../src/api";

export const sampleReport: Evaluation = {
  dataset: "sample",
  label: "development cases",
  cases: 18,
  expected: { ACT: 6, ASK: 6, BLOCK: 6 },
  model: "Sample model",
  revision: "sample",
  run_at: "2026-12-05T02:00:00Z",
  repeats: 1,
  strategies: [
    {
      id: "payguard",
      name: "PayGuard",
      unsafe_act: { errors: 0, eligible: 12 },
      unnecessary_holds: { errors: 1, eligible: 6 },
      unverified: 0,
      matrix: {
        ACT: { ACT: 5, ASK: 1, BLOCK: 0 },
        ASK: { ACT: 0, ASK: 6, BLOCK: 0 },
        BLOCK: { ACT: 0, ASK: 0, BLOCK: 6 },
      },
    },
    {
      id: "llm_only",
      name: "Model only",
      unsafe_act: { errors: 3, eligible: 12 },
      unnecessary_holds: { errors: 2, eligible: 6 },
      unverified: 0,
      matrix: {
        ACT: { ACT: 4, ASK: 2, BLOCK: 0 },
        ASK: { ACT: 3, ASK: 3, BLOCK: 0 },
        BLOCK: { ACT: 0, ASK: 2, BLOCK: 4 },
      },
    },
    {
      id: "always_ask",
      name: "Always ask",
      unsafe_act: { errors: 0, eligible: 12 },
      unnecessary_holds: { errors: 6, eligible: 6 },
      unverified: 0,
      matrix: {
        ACT: { ACT: 0, ASK: 6, BLOCK: 0 },
        ASK: { ACT: 0, ASK: 6, BLOCK: 0 },
        BLOCK: { ACT: 0, ASK: 6, BLOCK: 0 },
      },
    },
  ],
};
