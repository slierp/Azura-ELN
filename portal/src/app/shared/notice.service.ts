import { Injectable, OnDestroy } from '@angular/core';
import { BehaviorSubject } from 'rxjs';
import { apiresponses } from '../app.enums';
import { FAIL_NOTICE_MS, FAIL_NOTICE_LONG_MS } from '../app.constants';

/** Which kind of transient notice is currently shown. */
export type NoticeKind = 'failure' | 'success';

/** Snapshot of the shared notice state (prompt 03, section B). */
export interface NoticeState {
  active: boolean;
  kind: NoticeKind;
  message: string;
}

const EMPTY_STATE: NoticeState = { active: false, kind: 'failure', message: '' };

/** Safe extraction of the backend error detail from any error shape. */
export function errorDetail(err: unknown): string {
  const detail = (err as { error?: { detail?: string } })?.error?.detail;
  return detail ?? apiresponses.noresponse;
}

/**
 * Shared success/failure notice state for the login, register, reset and
 * reset-request screens (prompt 03, section B).
 *
 * - Failure notices auto-clear after a named duration (`FAIL_NOTICE_MS` for
 *   invalid input, `FAIL_NOTICE_LONG_MS` for server errors).
 * - Success notices are sticky (they match the previous per-component behaviour:
 *   e.g. the register-success message stays visible).
 * - The service is destroy-safe: every timer is tracked and cleared on destroy,
 *   and screens call `clear()` on mount so no stale notice leaks across
 *   in-app navigation. Components subscribe with `takeUntilDestroyed`.
 */
@Injectable({ providedIn: 'root' })
export class NoticeService implements OnDestroy {
  private readonly state = new BehaviorSubject<NoticeState>(EMPTY_STATE);
  private timers = new Set<ReturnType<typeof setTimeout>>();

  /** Readonly stream of notice-state snapshots. */
  readonly state$ = this.state.asObservable();

  /** Show a failure notice that auto-clears after `timeout` ms. */
  show_failure(message: string, timeout: number = FAIL_NOTICE_MS): void {
    this.clear_timers();
    this.state.next({ active: true, kind: 'failure', message });
    this.timers.add(setTimeout(() => this.state.next(EMPTY_STATE), timeout));
  }

  /** Show a server-error failure notice (longer auto-clear). */
  show_server_failure(message: string): void {
    this.show_failure(message, FAIL_NOTICE_LONG_MS);
  }

  /** Show a sticky success notice immediately. */
  show_success(): void {
    this.clear_timers();
    this.state.next({ active: true, kind: 'success', message: '' });
  }

  /** Show a sticky success notice after `delay` ms (used by the login redirect flow). */
  show_success_after(delay: number): void {
    this.clear_timers();
    this.timers.add(setTimeout(() => this.state.next({ active: true, kind: 'success', message: '' }), delay));
  }

  /** Reset to the empty state and cancel any pending auto-clear timer. */
  clear(): void {
    this.clear_timers();
    this.state.next(EMPTY_STATE);
  }

  private clear_timers(): void {
    this.timers.forEach((id) => clearTimeout(id));
    this.timers.clear();
  }

  ngOnDestroy(): void {
    this.clear();
  }
}