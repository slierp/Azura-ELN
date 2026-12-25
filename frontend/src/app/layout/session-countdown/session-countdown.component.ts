import { ChangeDetectionStrategy, Component, NgZone, OnDestroy, OnInit, PLATFORM_ID, computed, inject, output, signal } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { SessionService } from '../../core/session.service';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { environment } from '../../app.environment';
import { extrafields, shellfields, tooltips } from '../../app.enums';

/** Visual state of the session chip (prompt 06 C). */
export type SessionChipState = 'normal' | 'warning' | 'danger' | 'expired' | 'demo' | 'none';

const WARNING_MS = 15 * 60 * 1000;
const DANGER_MS = 5 * 60 * 1000;
const TICK_MS = 30 * 1000;

/**
 * The session chip (prompt 06 C): clock icon + remaining session time, moved
 * out of the sidebar where it used to sit as a meaningless `08:00`.
 *
 * - Reads `SessionService.expirationTime` / `sessionExpired` signals — it does
 *   not poll cookies or storage itself (prompt 06 A); the prompt-03 cookie
 *   rules stay in `AppComponentCore.readExpirationDate()`.
 * - Owns its tick: a single tracked interval, cleared on destroy (prompt 03
 *   B3 discipline).
 * - `--az-warning` under 15 minutes, `--az-danger` under 5 (CSS via
 *   `data-state`).
 * - Shows `extrafields.expired_s` when there is no session (prompt 03 B7) and
 *   a neutral `shellfields.demo_session` label in the static demo build, which
 *   has no session to count down (the fake `08:00` is gone).
 * - Emits `expired` when the countdown crosses zero mid-session so the shell
 *   can run its expired-session flow exactly once.
 */
@Component({
  selector: 'app-session-countdown',
  imports: [FontAwesomeModule, TooltipDirective],
  templateUrl: './session-countdown.component.html',
  styleUrl: './session-countdown.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SessionCountdownComponent implements OnInit, OnDestroy {
  private readonly session = inject(SessionService);
  private readonly platformId = inject(PLATFORM_ID);
  private readonly zone = inject(NgZone);

  /** Fired when the remaining time crosses zero while the app is open. */
  readonly expired = output<void>();

  readonly tooltips = tooltips;
  readonly expiredLabel = extrafields.expired_s;
  readonly demoLabel = shellfields.demo_session;

  /** Re-reads of the wall clock; the computed states below derive from it. */
  private readonly now = signal<number>(Date.now());

  private timer: ReturnType<typeof setInterval> | null = null;

  readonly state = computed<SessionChipState>(() => {
    if (this.session.sessionExpired()) { return 'expired'; }
    const expiration = this.session.expirationTime();
    if (!expiration) {
      // No expiration known: the static demo has no session at all; in the
      // real app this window only exists before `readExpirationDate()` runs.
      return environment.STATIC ? 'demo' : 'none';
    }
    const remaining = expiration.getTime() - this.now();
    if (remaining <= 0) { return 'expired'; }
    if (remaining < DANGER_MS) { return 'danger'; }
    if (remaining < WARNING_MS) { return 'warning'; }
    return 'normal';
  });

  readonly label = computed<string>(() => {
    switch (this.state()) {
      case 'expired': return this.expiredLabel;
      case 'demo': return this.demoLabel;
      case 'none': return '';
      default: return this.formatRemaining(
        (this.session.expirationTime()?.getTime() ?? 0) - this.now(),
      );
    }
  });

  /** Nothing to show before the shell resolved an expiration (and not demo). */
  readonly visible = computed<boolean>(() => this.state() !== 'none');

  ngOnInit(): void {
    if (!isPlatformBrowser(this.platformId) || environment.STATIC) { return; }
    // One tracked interval for the lifetime of the chip; cleared on destroy so
    // no callback can fire against a detached component (prompt 03 B3).
    this.timer = this.zone.runOutsideAngular(() => setInterval(() => this.tick(), TICK_MS));
  }

  ngOnDestroy(): void {
    if (this.timer !== null) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  private tick(): void {
    this.zone.run(() => {
      this.now.set(Date.now());
      const expiration = this.session.expirationTime();
      if (expiration && !this.session.sessionExpired() && expiration.getTime() <= Date.now()) {
        this.expired.emit();
      }
    });
  }

  /** `HH:MM` with leading zeros — the legacy `expiration_str` format. */
  private formatRemaining(remainingMs: number): string {
    const totalMinutes = Math.max(0, Math.floor(remainingMs / 60000));
    const hours = Math.floor(totalMinutes / 60);
    const minutes = totalMinutes % 60;
    const pad = (value: number): string => (value > 9 ? '' : '0') + value;
    return `${pad(hours)}:${pad(minutes)}`;
  }
}