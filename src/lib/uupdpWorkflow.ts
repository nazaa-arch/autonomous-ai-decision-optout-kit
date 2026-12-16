import type {
  AuditVerificationResult,
  ComplianceReport,
  DecisionOutcome,
  DecisionRecord,
  ObjectionStatus,
  ObjectionTicket,
  PolicyCheckResult,
  UUPDPArticle,
} from "./types";

export const UUPDP_ARTICLE_META: Record<
  UUPDPArticle,
  { label: string; summary: string; defaultSlaHours: number }
> = {
  PASAL_8_ERASURE_STOP: {
    label: "Pasal 8 UU PDP — Pengakhiran & Penghapusan",
    summary: "Hak subjek data untuk mengakhiri pemrosesan, menghapus, atau memusnahkan data pribadi.",
    defaultSlaHours: 72,
  },
  PASAL_9_CONSENT_WITHDRAWAL: {
    label: "Pasal 9 UU PDP — Penarikan Persetujuan",
    summary: "Hak subjek data untuk menarik kembali persetujuan pemrosesan yang telah diberikan.",
    defaultSlaHours: 72,
  },
  PASAL_10_AUTOMATED_DECISION_OBJECTION: {
    label: "Pasal 10 UU PDP — Keberatan Keputusan Otomatis",
    summary:
      "Hak menolak keputusan yang hanya didasarkan pada pemrosesan otomatis termasuk pemrofilan.",
    defaultSlaHours: 72,
  },
  PASAL_11_PROCESSING_RESTRICTION: {
    label: "Pasal 11 UU PDP — Pembatasan Pemrosesan",
    summary: "Hak menunda atau membatasi pemrosesan data pribadi secara proporsional.",
    defaultSlaHours: 72,
  },
};

export function remainingSlaHours(slaDeadlineIso: string, now = new Date()): number {
  const diffMs = new Date(slaDeadlineIso).getTime() - now.getTime();
  return Math.round(diffMs / (1000 * 60 * 60));
}

export function shortHash(hash: string): string {
  if (!hash) return "-";
  return `${hash.slice(0, 10)}...${hash.slice(-6)}`;
}

export class DecisionOptOutClient {
  private readonly baseUrl: string;

  constructor(
    baseUrl = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
  ) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data?.error || data?.detail || `HTTP ${res.status}`);
    }
    return data as T;
  }

  async listDecisions(limit = 50): Promise<DecisionRecord[]> {
    const res = await this.request<{ items: DecisionRecord[] }>(
      `/v1/decisions?limit=${limit}`
    );
    return res.items;
  }

  async listObjections(limit = 50): Promise<ObjectionTicket[]> {
    const res = await this.request<{ items: ObjectionTicket[] }>(
      `/v1/objections?limit=${limit}`
    );
    return res.items;
  }

  async getComplianceReport(): Promise<ComplianceReport> {
    return this.request<ComplianceReport>("/v1/compliance-report");
  }

  async verifyLedger(): Promise<AuditVerificationResult> {
    return this.request<AuditVerificationResult>("/v1/ledger/verify");
  }

  async checkPolicy(
    subjectId: string,
    purpose: string
  ): Promise<PolicyCheckResult> {
    return this.request<PolicyCheckResult>("/v1/policy-check", {
      method: "POST",
      body: JSON.stringify({ subject_id: subjectId, purpose }),
    });
  }

  async submitObjection(input: {
    subject_id: string;
    purpose: string;
    article: UUPDPArticle;
    reason: string;
    decision_id?: string;
  }): Promise<ObjectionTicket> {
    return this.request<ObjectionTicket>("/v1/objections", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async resolveObjection(
    ticketId: string,
    input: {
      reviewer: string;
      resolution_status: ObjectionStatus;
      resolution_notes: string;
      human_override_outcome?: DecisionOutcome;
    }
  ): Promise<{ ticket: ObjectionTicket; override_decision: DecisionRecord | null }> {
    return this.request(`/v1/objections/${ticketId}/resolve`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }
}

export const SAMPLE_DECISIONS: DecisionRecord[] = [
  {
    decision_id: "dec_sample_01",
    agent_id: "credit-scoring-agent",
    agent_version: "2.3.1",
    subject_hash: "subj_9b4f21c8e3a10d22f1c7a89b100e4412",
    purpose: "micro_credit_scoring",
    outcome: "DENIED",
    confidence: 0.84,
    risk_tier: "HIGH",
    automated_only: true,
    profiling_used: true,
    legal_or_significant_effect: true,
    requires_human_review: false,
    input_features_summary: { debt_to_income: 0.48, tenure_months: 14 },
    rationale:
      "Automated scoring below threshold 0.65 due to seasonal cashflow variance.",
    model_metadata: { model: "xgb-credit-v2" },
    created_at: "2026-12-16T08:15:00+00:00",
    prev_hash: "0".repeat(64),
    record_hash: "8f31c9a0d122ef45ab7712c9a0d122ef45ab7712c9a0d122ef45ab7712c9a0d1",
    blocked_by_optout: false,
    linked_objection_id: null,
  },
  {
    decision_id: "dec_sample_02",
    agent_id: "credit-scoring-agent",
    agent_version: "2.3.1",
    subject_hash: "subj_9b4f21c8e3a10d22f1c7a89b100e4412",
    purpose: "micro_credit_scoring",
    outcome: "OPTED_OUT_FALLBACK",
    confidence: 0.81,
    risk_tier: "HIGH",
    automated_only: false,
    profiling_used: true,
    legal_or_significant_effect: true,
    requires_human_review: true,
    input_features_summary: { retry_batch: true },
    rationale:
      "[UU PDP OPT-OUT ENFORCED: PASAL_10_AUTOMATED_DECISION_OBJECTION] Automated outcome (DENIED) suppressed and routed to human review.",
    model_metadata: { model: "xgb-credit-v2" },
    created_at: "2026-12-16T09:00:00+00:00",
    prev_hash: "8f31c9a0d122ef45ab7712c9a0d122ef45ab7712c9a0d122ef45ab7712c9a0d1",
    record_hash: "4d19aa33c2019b7e11aa33c2019b7e11aa33c2019b7e11aa33c2019b7e11aa33",
    blocked_by_optout: true,
    linked_objection_id: null,
  },
];

export const SAMPLE_OBJECTIONS: ObjectionTicket[] = [
  {
    ticket_id: "obj_sample_01",
    decision_id: "dec_sample_01",
    subject_hash: "subj_9b4f21c8e3a10d22f1c7a89b100e4412",
    purpose: "micro_credit_scoring",
    article: "PASAL_10_AUTOMATED_DECISION_OBJECTION",
    reason:
      "Mengajukan keberatan atas keputusan kredit otomatis dan meminta evaluasi analis manusia.",
    status: "SUBMITTED",
    sla_deadline: "2026-12-19T08:30:00+00:00",
    assigned_reviewer: null,
    resolution_notes: null,
    human_override_outcome: null,
    created_at: "2026-12-16T08:30:00+00:00",
    updated_at: "2026-12-16T08:30:00+00:00",
  },
];
