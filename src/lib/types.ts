export type DecisionOutcome =
  | "APPROVED"
  | "DENIED"
  | "FLAGGED"
  | "ESCALATED"
  | "DEFERRED"
  | "OPTED_OUT_FALLBACK"
  | "HUMAN_OVERRIDE";

export type RiskTier = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export type UUPDPArticle =
  | "PASAL_8_ERASURE_STOP"
  | "PASAL_9_CONSENT_WITHDRAWAL"
  | "PASAL_10_AUTOMATED_DECISION_OBJECTION"
  | "PASAL_11_PROCESSING_RESTRICTION";

export type ObjectionStatus =
  | "SUBMITTED"
  | "UNDER_HUMAN_REVIEW"
  | "UPHELD_OPTED_OUT"
  | "HUMAN_OVERRIDE_APPLIED"
  | "REJECTED_WITH_BASIS";

export interface DecisionRecord {
  decision_id: string;
  agent_id: string;
  agent_version: string;
  subject_hash: string;
  purpose: string;
  outcome: DecisionOutcome;
  confidence: number;
  risk_tier: RiskTier;
  automated_only: boolean;
  profiling_used: boolean;
  legal_or_significant_effect: boolean;
  requires_human_review: boolean;
  input_features_summary: Record<string, unknown>;
  rationale: string;
  model_metadata: Record<string, unknown>;
  created_at: string;
  prev_hash: string;
  record_hash: string;
  blocked_by_optout: boolean;
  linked_objection_id: string | null;
}

export interface OptOutPreference {
  optout_id: string;
  subject_hash: string;
  purpose: string;
  article: UUPDPArticle;
  active: boolean;
  provisional: boolean;
  source_ticket_id: string | null;
  reason: string;
  created_at: string;
  updated_at: string;
}

export interface ObjectionTicket {
  ticket_id: string;
  decision_id: string | null;
  subject_hash: string;
  purpose: string;
  article: UUPDPArticle;
  reason: string;
  status: ObjectionStatus;
  sla_deadline: string;
  assigned_reviewer: string | null;
  resolution_notes: string | null;
  human_override_outcome: DecisionOutcome | null;
  created_at: string;
  updated_at: string;
}

export interface PolicyCheckResult {
  subject_hash: string;
  purpose: string;
  automated_allowed: boolean;
  requires_human_fallback: boolean;
  matching_optouts: OptOutPreference[];
  advisory: string;
}

export interface AuditVerificationResult {
  valid: boolean;
  total_records: number;
  broken_at_index: number | null;
  broken_decision_id: string | null;
  message: string;
}

export interface ComplianceReport {
  generated_at: string;
  total_decisions: number;
  automated_only_decisions: number;
  high_or_critical_risk_decisions: number;
  blocked_by_optout_count: number;
  human_review_required_count: number;
  active_optouts: number;
  total_objections: number;
  open_objections: number;
  overdue_sla_objections: number;
  human_override_count: number;
  ledger_integrity: AuditVerificationResult;
  article_breakdown: Record<string, number>;
  readiness_notes: string[];
}
