"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type {
  ComplianceReport,
  DecisionRecord,
  ObjectionTicket,
  PolicyCheckResult,
  UUPDPArticle,
} from "@/lib/types";
import {
  DecisionOptOutClient,
  SAMPLE_DECISIONS,
  SAMPLE_OBJECTIONS,
  UUPDP_ARTICLE_META,
  remainingSlaHours,
  shortHash,
} from "@/lib/uupdpWorkflow";

export default function DashboardPage() {
  const client = useMemo(() => new DecisionOptOutClient(), []);

  const [decisions, setDecisions] = useState<DecisionRecord[]>(SAMPLE_DECISIONS);
  const [objections, setObjections] = useState<ObjectionTicket[]>(SAMPLE_OBJECTIONS);
  const [report, setReport] = useState<ComplianceReport | null>(null);
  const [apiConnected, setApiConnected] = useState<boolean>(false);
  const [statusMessage, setStatusMessage] = useState<string>("");

  // Policy pre-check form state
  const [checkSubject, setCheckSubject] = useState("nik-3174011992050004");
  const [checkPurpose, setCheckPurpose] = useState("micro_credit_scoring");
  const [policyResult, setPolicyResult] = useState<PolicyCheckResult | null>(null);

  // Objection submission form state
  const [objSubject, setObjSubject] = useState("nik-3174011992050004");
  const [objPurpose, setObjPurpose] = useState("micro_credit_scoring");
  const [objArticle, setObjArticle] = useState<UUPDPArticle>(
    "PASAL_10_AUTOMATED_DECISION_OBJECTION"
  );
  const [objReason, setObjReason] = useState(
    "Menolak keputusan otomatis sepenuhnya dan meminta tinjauan analis manusia."
  );

  const refreshData = useCallback(async () => {
    try {
      const [decs, objs, rep] = await Promise.all([
        client.listDecisions(50),
        client.listObjections(50),
        client.getComplianceReport(),
      ]);
      setDecisions(decs);
      setObjections(objs);
      setReport(rep);
      setApiConnected(true);
      setStatusMessage("Terhubung ke backend Python Decision & UU PDP API.");
    } catch {
      setApiConnected(false);
      setStatusMessage(
        "Mode pratinjau offline — jalankan `python -m decision_optout serve` atau FastAPI untuk data langsung."
      );
    }
  }, [client]);

  useEffect(() => {
    void refreshData();
  }, [refreshData]);

  async function handlePolicyCheck(e: React.FormEvent) {
    e.preventDefault();
    if (!apiConnected) {
      setStatusMessage("Hubungkan backend API untuk menjalankan policy check langsung.");
      return;
    }
    try {
      const res = await client.checkPolicy(checkSubject, checkPurpose);
      setPolicyResult(res);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Policy check gagal.");
    }
  }

  async function handleSubmitObjection(e: React.FormEvent) {
    e.preventDefault();
    if (!apiConnected) {
      setStatusMessage("Hubungkan backend API untuk mengirim keberatan UU PDP.");
      return;
    }
    try {
      const created = await client.submitObjection({
        subject_id: objSubject,
        purpose: objPurpose,
        article: objArticle,
        reason: objReason,
      });
      setStatusMessage(
        `Tiket keberatan ${created.ticket_id} dibuat dengan proteksi opt-out sementara.`
      );
      await refreshData();
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Gagal membuat tiket.");
    }
  }

  async function handleQuickResolve(ticketId: string) {
    if (!apiConnected) return;
    try {
      await client.resolveObjection(ticketId, {
        reviewer: "dpo-officer-panel",
        resolution_status: "HUMAN_OVERRIDE_APPLIED",
        resolution_notes: "Evaluasi manusia selesai; keputusan otomatis diganti manual.",
        human_override_outcome: "APPROVED",
      });
      setStatusMessage(`Tiket ${ticketId} diselesaikan dengan human override.`);
      await refreshData();
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Gagal menyelesaikan tiket.");
    }
  }

  const ledgerValid = report ? report.ledger_integrity.valid : true;

  return (
    <main className="container">
      <header className="header">
        <div>
          <h1 className="title">Autonomous AI Decision-Log &amp; UU PDP Opt-Out Kit</h1>
          <p className="subtitle">
            Audit trail hash-chain SHA-256 untuk agen AI otonom &amp; alur keberatan
            otomatis Pasal 8/9/10/11 UU No. 27/2022.
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.6rem", alignItems: "center" }}>
          <span className={`badge ${apiConnected ? "badge-ok" : "badge-warn"}`}>
            {apiConnected ? "API Live" : "Offline Preview"}
          </span>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void refreshData()}
          >
            Refresh
          </button>
        </div>
      </header>

      {statusMessage && (
        <div className="card" style={{ marginBottom: "1.25rem", fontSize: "0.9rem" }}>
          {statusMessage}
        </div>
      )}

      <section className="grid-kpi">
        <div className="card">
          <div className="kpi-label">Total Keputusan AI</div>
          <div className="kpi-value">
            {report ? report.total_decisions : decisions.length}
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Diblokir Opt-Out UU PDP</div>
          <div className="kpi-value">
            {report
              ? report.blocked_by_optout_count
              : decisions.filter((d) => d.blocked_by_optout).length}
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Keberatan Terbuka (SLA 72j)</div>
          <div className="kpi-value">
            {report
              ? report.open_objections
              : objections.filter((o) => o.status === "SUBMITTED").length}
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Integritas Hash-Chain Ledger</div>
          <div className="kpi-value" style={{ fontSize: "1.15rem" }}>
            <span className={`badge ${ledgerValid ? "badge-ok" : "badge-danger"}`}>
              {ledgerValid ? "SHA-256 Verified" : "Tamper Detected"}
            </span>
          </div>
        </div>
      </section>

      <section className="grid-two">
        <form className="card" onSubmit={handlePolicyCheck}>
          <h2 style={{ marginTop: 0, fontSize: "1.1rem" }}>
            Pre-Inference Agent Opt-Out Guard
          </h2>
          <p className="subtitle" style={{ marginBottom: "1rem" }}>
            Agen AI wajib memeriksa status opt-out subjek data sebelum mengeksekusi
            keputusan otomatis.
          </p>
          <div className="field">
            <label htmlFor="check-subject">ID Subjek Data (di-hash HMAC-SHA256)</label>
            <input
              id="check-subject"
              value={checkSubject}
              onChange={(e) => setCheckSubject(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="check-purpose">Tujuan Pemrosesan</label>
            <input
              id="check-purpose"
              value={checkPurpose}
              onChange={(e) => setCheckPurpose(e.target.value)}
              required
            />
          </div>
          <button type="submit" className="btn">
            Periksa Izin Pemrosesan Otomatis
          </button>

          {policyResult && (
            <div style={{ marginTop: "1rem", fontSize: "0.88rem" }}>
              <span
                className={`badge ${
                  policyResult.automated_allowed ? "badge-ok" : "badge-danger"
                }`}
              >
                {policyResult.automated_allowed
                  ? "Automated AI Permitted"
                  : "Blocked — Human Fallback Required"}
              </span>
              <p style={{ marginTop: "0.5rem", color: "var(--muted)" }}>
                {policyResult.advisory}
              </p>
            </div>
          )}
        </form>

        <form className="card" onSubmit={handleSubmitObjection}>
          <h2 style={{ marginTop: 0, fontSize: "1.1rem" }}>
            Ajukan Keberatan &amp; Opt-Out UU PDP
          </h2>
          <div className="field">
            <label htmlFor="obj-subject">ID Subjek Data</label>
            <input
              id="obj-subject"
              value={objSubject}
              onChange={(e) => setObjSubject(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="obj-purpose">Ruang Lingkup Tujuan (`*` untuk semua)</label>
            <input
              id="obj-purpose"
              value={objPurpose}
              onChange={(e) => setObjPurpose(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="obj-article">Dasar Hak UU PDP</label>
            <select
              id="obj-article"
              value={objArticle}
              onChange={(e) => setObjArticle(e.target.value as UUPDPArticle)}
            >
              {(Object.keys(UUPDP_ARTICLE_META) as UUPDPArticle[]).map((art) => (
                <option key={art} value={art}>
                  {UUPDP_ARTICLE_META[art].label}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="obj-reason">Alasan Keberatan</label>
            <textarea
              id="obj-reason"
              rows={2}
              value={objReason}
              onChange={(e) => setObjReason(e.target.value)}
              required
            />
          </div>
          <button type="submit" className="btn">
            Kirim Keberatan &amp; Aktifkan Hold Sementara
          </button>
        </form>
      </section>

      <section className="card" style={{ marginBottom: "1.5rem" }}>
        <h2 style={{ marginTop: 0, fontSize: "1.1rem" }}>
          Antrean Keberatan &amp; Tinjauan Manusia (UU PDP)
        </h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Ticket ID</th>
                <th>Subjek (Pseudonim)</th>
                <th>Pasal UU PDP</th>
                <th>Tujuan</th>
                <th>Status</th>
                <th>Sisa SLA</th>
                <th>Aksi</th>
              </tr>
            </thead>
            <tbody>
              {objections.map((ticket) => (
                <tr key={ticket.ticket_id}>
                  <td className="mono">{ticket.ticket_id}</td>
                  <td className="mono">{shortHash(ticket.subject_hash)}</td>
                  <td>{ticket.article}</td>
                  <td>{ticket.purpose}</td>
                  <td>
                    <span
                      className={`badge ${
                        ticket.status === "SUBMITTED" ||
                        ticket.status === "UNDER_HUMAN_REVIEW"
                          ? "badge-warn"
                          : "badge-ok"
                      }`}
                    >
                      {ticket.status}
                    </span>
                  </td>
                  <td>{remainingSlaHours(ticket.sla_deadline)} jam</td>
                  <td>
                    {ticket.status === "SUBMITTED" && apiConnected ? (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => void handleQuickResolve(ticket.ticket_id)}
                      >
                        Terapkan Human Override
                      </button>
                    ) : (
                      <span style={{ color: "var(--muted)" }}>
                        {ticket.assigned_reviewer || "-"}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card">
        <h2 style={{ marginTop: 0, fontSize: "1.1rem" }}>
          Ledger Keputusan AI Otonom (Tamper-Evident)
        </h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Decision ID</th>
                <th>Agent</th>
                <th>Tujuan</th>
                <th>Outcome</th>
                <th>Risk</th>
                <th>Mode</th>
                <th>Hash Rantai</th>
              </tr>
            </thead>
            <tbody>
              {decisions.map((dec) => (
                <tr key={dec.decision_id}>
                  <td className="mono">{dec.decision_id}</td>
                  <td>
                    {dec.agent_id}{" "}
                    <span className="mono" style={{ color: "var(--muted)" }}>
                      v{dec.agent_version}
                    </span>
                  </td>
                  <td>{dec.purpose}</td>
                  <td>
                    <span
                      className={`badge ${
                        dec.blocked_by_optout ? "badge-warn" : "badge-info"
                      }`}
                    >
                      {dec.outcome}
                    </span>
                  </td>
                  <td>{dec.risk_tier}</td>
                  <td>
                    {dec.automated_only ? "Automated-Only" : "Human-in-the-Loop"}
                  </td>
                  <td className="mono">{shortHash(dec.record_hash)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}
