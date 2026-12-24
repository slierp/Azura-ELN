import { Injectable, signal, OnDestroy } from '@angular/core';
import { Observable, EMPTY, finalize } from 'rxjs';

/**
 * Suppresses re-entrant refreshes and owns the "disable the refresh button for a
 * few seconds" cooldown that 9 components used to hand-roll with `enable_refresh`
 * + `setTimeout` (prompt 04, cluster C).
 *
 * Not a root singleton: each component that has a refresh button lists this in
 * its `providers` so the cooldown state is isolated per page (matching the old
 * per-component `enable_refresh` field).
 *
 * Timing: `COOLDOWN_MS` (5 s) reproduces the previous `setTimeout(…, 5000)`
 * behaviour so nothing surprises users mid-migration.
 */
@Injectable()
export class RefreshGuardService implements OnDestroy {
  static readonly COOLDOWN_MS = 5000;

  private readonly _cooledDown = signal<boolean>(true);
  /** `true` while the refresh control may be used; drives the button/spinner swap. */
  readonly cooledDown = this._cooledDown.asReadonly();

  private inFlight = false;
  private cooldownTimer?: ReturnType<typeof setTimeout>;

  /**
   * Run a refresh request. While one is in flight, or during the cooldown, the
   * call is suppressed and `EMPTY` is returned (so callers can subscribe
   * unconditionally without triggering a second request).
   */
  run<T>(obs$: Observable<T>, cooldownMs: number = RefreshGuardService.COOLDOWN_MS): Observable<T> {
    if (this.inFlight || !this._cooledDown()) {
      return EMPTY;
    }
    this.inFlight = true;
    this._cooledDown.set(false);
    this.clearCooldown();
    return obs$.pipe(
      finalize(() => {
        this.inFlight = false;
        this.startCooldown(cooldownMs);
      })
    );
  }

  /**
   * Disable the refresh control for `ms`, then re-enable it. Used for the initial
   * page-load debounce ("disable clicking refresh right away") that components
   * previously expressed as a bare `setTimeout` in `ngOnInit`.
   */
  lock(ms: number = RefreshGuardService.COOLDOWN_MS): void {
    this._cooledDown.set(false);
    this.clearCooldown();
    this.cooldownTimer = setTimeout(() => {
      this.cooldownTimer = undefined;
      this._cooledDown.set(true);
    }, ms);
  }

  private startCooldown(ms: number): void {
    this.clearCooldown();
    this.cooldownTimer = setTimeout(() => {
      this.cooldownTimer = undefined;
      this._cooledDown.set(true);
    }, ms);
  }

  private clearCooldown(): void {
    if (this.cooldownTimer !== undefined) {
      clearTimeout(this.cooldownTimer);
      this.cooldownTimer = undefined;
    }
  }

  ngOnDestroy(): void {
    this.clearCooldown();
  }
}