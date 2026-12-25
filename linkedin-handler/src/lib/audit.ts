import type { AuditEvent, LinkedInAccountStatus } from "../types/desktop";

export type AuditStatusFilter = "all" | "errors" | "successful";

function parseIsoMs(iso: string | null | undefined): number {
  if (!iso) return 0;
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? 0 : ms;
}

/** Return the ID of the newest successful LinkedIn OAuth connection event, if present. */
export function findLatestConnectedEventId(events: AuditEvent[]): string | null {
  let latestId: string | null = null;
  let latestMs = -1;
  for (const ev of events) {
    if (ev.action === "linkedin.oauth.connected" && ev.status === "success") {
      const ms = parseIsoMs(ev.created_at);
      if (ms >= latestMs) {
        latestMs = ms;
        latestId = ev.id;
      }
    }
  }
  return latestId;
}

/**
 * Determine whether an OAuth denial/error event is a superseded historical attempt
 * rather than an active connection failure.
 */
export function isHistoricalOAuthDenial(
  ev: AuditEvent,
  allEvents: AuditEvent[],
  account?: LinkedInAccountStatus | null
): boolean {
  if (ev.action !== "linkedin.oauth.denied") {
    return false;
  }
  if (account?.connected) {
    return true;
  }
  const evMs = parseIsoMs(ev.created_at);
  if (account?.connected_at && parseIsoMs(account.connected_at) > evMs) {
    return true;
  }
  return allEvents.some(
    (other) =>
      other.id !== ev.id &&
      (other.action === "linkedin.oauth.connected" ||
        other.action === "linkedin.oauth.refreshed" ||
        other.action === "linkedin.oauth.disconnected") &&
      parseIsoMs(other.created_at) >= evMs
  );
}

/** Extract safe human-readable context (e.g. denial reason, display name, scopes) from audit details. */
export function extractAuditDetailSummary(ev: AuditEvent): string | null {
  const details = ev.details || {};
  const reason = typeof details.reason === "string" ? details.reason.trim() : "";
  const error = typeof details.error === "string" ? details.error.trim() : "";
  if (reason) return reason;
  if (error) return error;

  if (ev.action === "linkedin.oauth.connected") {
    const name = typeof details.display_name === "string" ? details.display_name.trim() : "";
    const scopes = Array.isArray(details.granted_scopes)
      ? details.granted_scopes.filter((s): s is string => typeof s === "string" && s.length > 0)
      : [];
    const parts: string[] = [];
    if (name) parts.push(`Connected as ${name}`);
    if (scopes.length > 0) parts.push(`Scopes: ${scopes.join(", ")}`);
    return parts.length > 0 ? parts.join(" · ") : null;
  }

  const filename = typeof details.filename === "string" ? details.filename.trim() : "";
  if (filename) return `File: ${filename}`;

  const model = typeof details.model === "string" ? details.model.trim() : "";
  if (model) return `Model: ${model}`;

  return null;
}

export function filterAuditEvents(
  events: AuditEvent[],
  filter: AuditStatusFilter
): AuditEvent[] {
  if (filter === "errors") {
    return events.filter((ev) => ev.status === "error" || ev.status === "warning");
  }
  if (filter === "successful") {
    return events.filter((ev) => ev.status === "success");
  }
  return events;
}
