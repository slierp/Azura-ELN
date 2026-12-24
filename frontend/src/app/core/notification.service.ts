import { Injectable, signal, OnDestroy } from '@angular/core';

/** Visual kind of a notice; maps 1:1 onto the Bulma colour classes. */
export type NotificationKind = 'success' | 'error' | 'info';

/** A single queued notice. `id` is stable so the feed can track it. */
export interface AppNotification {
  id: number;
  kind: NotificationKind;
  message: string;
}

/**
 * The one CRUD feedback/refresh spine (prompt 04, cluster C).
 *
 * Before: 31 components each carried `read_success`/`save_success`/`save_fail`
 * flags plus hand-rolled `setTimeout` timers, and rendered per-page
 * `<div class="notification …">` blocks through the `[appNotification]`
 * directive. Now components call `success()/fail()/info()` and the single
 * shell-level `NotificationFeedComponent` renders the queue.
 *
 * Timing: the old directive auto-dismissed every notice after `AUTO_DISMISS_MS`
 * (5 s) regardless of the component's flag timer, so 5 s is what users actually
 * saw; that is the default here. A per-call `durationMs` is available for the
 * rare case that needs to differ.
 *
 * Destroy-safe: every auto-dismiss timer is tracked and cleared on dismiss, on
 * being pushed out of the capped stack, and in `ngOnDestroy` — no timer survives
 * the service (root services live for the app lifetime, but the guarantee keeps
 * it testable and prevents stale callbacks).
 */
@Injectable({ providedIn: 'root' })
export class NotificationService implements OnDestroy {
  /** Matches the retired NotificationDirective's AUTO_DISMISS_MS. */
  static readonly AUTO_DISMISS_MS = 5000;
  /** Cap the visible stack so a burst of failures cannot overflow the shell. */
  static readonly MAX_VISIBLE = 3;

  private readonly _notifications = signal<AppNotification[]>([]);
  /** Reactive state; the feed template re-renders when this changes. */
  readonly notifications = this._notifications.asReadonly();

  private nextId = 1;
  private readonly timers = new Map<number, ReturnType<typeof setTimeout>>();

  success(message: string, durationMs: number = NotificationService.AUTO_DISMISS_MS): void {
    this.push('success', message, durationMs);
  }

  info(message: string, durationMs: number = NotificationService.AUTO_DISMISS_MS): void {
    this.push('info', message, durationMs);
  }

  fail(message: string, durationMs: number = NotificationService.AUTO_DISMISS_MS): void {
    this.push('error', message, durationMs);
  }

  private push(kind: NotificationKind, message: string, durationMs: number): void {
    const id = this.nextId++;
    const next = [...this._notifications(), { id, kind, message }];

    // Cap the stack: drop (and forget the timers of) the oldest entries.
    const overflow = next.length - NotificationService.MAX_VISIBLE;
    const dropped = overflow > 0 ? next.slice(0, overflow) : [];
    const visible = overflow > 0 ? next.slice(overflow) : next;
    for (const entry of dropped) {
      this.cancelTimer(entry.id);
    }

    this._notifications.set(visible);
    if (durationMs > 0) {
      this.timers.set(id, setTimeout(() => this.dismiss(id), durationMs));
    }
  }

  /** Remove a notice immediately (and cancel its pending auto-dismiss). */
  dismiss(id: number): void {
    this.cancelTimer(id);
    this._notifications.update(list => list.filter(n => n.id !== id));
  }

  /** Drop every notice and cancel all pending timers. */
  clear(): void {
    for (const id of [...this.timers.keys()]) {
      this.cancelTimer(id);
    }
    this._notifications.set([]);
  }

  private cancelTimer(id: number): void {
    const timer = this.timers.get(id);
    if (timer !== undefined) {
      clearTimeout(timer);
      this.timers.delete(id);
    }
  }

  ngOnDestroy(): void {
    // Destroy-safe: no timer survives the service.
    this.clear();
  }
}