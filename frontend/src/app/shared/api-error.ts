/**
 * Safe backend-error extraction (prompt 03, defect B2).
 *
 * The 72 former error handlers that interpolated the backend error detail without
 * guarding crashed inside the error handler whenever `err.error` was `undefined`, a
 * plain string or a gateway HTML page. `describeApiError` tolerates every shape
 * Angular's `HttpClient` can produce and always returns something useful:
 *
 * 1. `error.detail`            — Django REST framework JSON errors
 * 2. `error.message`           — other JSON error bodies (and network `TypeError`s,
 *                                whose `.message` is the reason, e.g. "fetch failed")
 * 3. string `error` body       — plain-text bodies; gateway HTML pages are skipped
 * 4. `statusText`              — last resort before the caller's `fallback`
 *
 * A numeric HTTP status is prefixed when available, preserving the previous
 * "404 <detail>" display convention.
 */
export interface ApiErrorShape {
  status?: number;
  statusText?: string;
  error?: unknown;
}

function nonEmptyText(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim().length > 0 ? value.trim() : undefined;
}

export function describeApiError(err: unknown, fallback: string): string {
  const shape = (err ?? {}) as ApiErrorShape;
  const body = shape.error;

  let detail: string | undefined;
  if (body !== null && typeof body === 'object') {
    const obj = body as { detail?: unknown; message?: unknown };
    detail = nonEmptyText(obj.detail) ?? nonEmptyText(obj.message);
  } else if (typeof body === 'string') {
    const trimmed = body.trim();
    // A plain-text body is usable; a gateway HTML page is not message material.
    detail = trimmed.length > 0 && !trimmed.startsWith('<') ? trimmed : undefined;
  }
  if (detail === undefined) {
    detail = nonEmptyText(shape.statusText);
  }

  const message = detail ?? fallback;
  const status = typeof shape.status === 'number' && Number.isFinite(shape.status) && shape.status > 0
    ? String(shape.status)
    : undefined;
  return status === undefined ? message : `${status} ${message}`;
}