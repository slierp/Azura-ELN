import { Component, Inject, OnDestroy, OnInit, DOCUMENT, ChangeDetectionStrategy, PLATFORM_ID, inject, computed, signal } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { environment } from './app.environment';

import { AppService } from './app.service';
import { extrafields, shellfields } from './app.enums';
import { isPlatformBrowser } from '@angular/common';
import { Subscription } from 'rxjs';
import { SharedService } from './shared/shared.service';
import { SessionService } from './core/session.service';
import { NavStateService } from './core/nav-state.service';
import { NoticeHostComponent } from './layout/notice-host/notice-host.component';
import { SideNavComponent } from './layout/side-nav/side-nav.component';
import { TopbarComponent } from './layout/topbar/topbar.component';
import { MobileNavDrawerComponent } from './layout/mobile-nav-drawer/mobile-nav-drawer.component';

const TIMEOUT_DURATION = 5000;
const CHECK_MESSAGES_INTERVAL = 60 * 1000;

function isIterable(obj: any): obj is Iterable<any> {
  return obj != null && typeof obj[Symbol.iterator] === 'function';
}

/**
 * The app shell (prompt 06). The 389-line template that rendered the whole
 * navigation twice is gone: the sidebar, drawer, topbar, notice host and
 * session chip are standalone `src/app/layout/` components built on the
 * prompt-04 nav model, and this component only orchestrates session state.
 *
 * Session logic stays where prompt 03 put it — the cookie/localStorage rules
 * (B7) and the tracked timers (B3) live here, the resulting state lives in
 * `SessionService` signals (`expirationTime`, `sessionExpired`) which the
 * shell components read instead of polling.
 */
@Component({
    selector: 'app-root',
    imports: [RouterOutlet, NoticeHostComponent, SideNavComponent, TopbarComponent, MobileNavDrawerComponent],
    templateUrl: './app.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './app.component.css'
})
export class AppComponentCore implements OnInit, OnDestroy {
  // Browser-only work (session cookies, message polling, countdown) must not run
  // during SSR/prerender: the prerender worker's document has no cookie support
  // (domino throws NotYetImplemented, which fails the router navigation and makes
  // the prerenderer report "The content returned was empty" — prompt 03 B1).
  private readonly platformId: Object = inject(PLATFORM_ID);

  version = environment.VERSION;

  // Session globals (locale/timezone/type) and the expiration signals live in
  // SessionService (prompt 04 B, prompt 06 A); the shell seeds them at startup.
  readonly session = inject(SessionService);
  /** Persisted sidebar/rail state (`nav_state`), read by the shell grid. */
  readonly navState = inject(NavStateService);

  readonly extrafields = extrafields;
  readonly shellfields = shellfields;

  /** Mobile drawer visibility (topbar hamburger ↔ drawer). */
  readonly drawerOpen = signal(false);
  readonly logout_started = signal(false);
  readonly new_message = signal(false);
  /** Seconds left until the expired-session redirect fires (prompt 06 F). */
  readonly redirect_seconds = signal(0);
  readonly redirectLabel = computed(() =>
    $localize`Redirecting to the login portal in ${this.redirect_seconds()} seconds`);

  messages_cookie_checked: boolean = false;
  messages_subscription: Subscription | null = null;

  // Every shell timer (message polling chain, redirect countdown, logout
  // delay) is tracked so ngOnDestroy can clear it — the recursive setTimeout
  // chains used to outlive the shell (prompt 03 B3).
  private readonly timers = new Set<ReturnType<typeof setTimeout>>();

  private scheduleTimer(callback: () => void, delayMs: number): void {
    const id = setTimeout(() => {
      this.timers.delete(id);
      callback();
    }, delayMs);
    this.timers.add(id);
  }

  constructor(
    private appService: AppService,
    @Inject(DOCUMENT) private _doc: Document,
    private sharedService: SharedService,
  ) {
    if (isPlatformBrowser(this.platformId)) {
      this.checkMessagesCookie();
    }
  }

  ngOnInit() {
    // SSR/prerender: no session cookies, no message polling, no countdown —
    // those are browser-only concerns (prompt 03 B1/B3).
    if (!isPlatformBrowser(this.platformId)) {
      return;
    }
    // Initialize expiration and account privileges on component initialization
    this.readExpirationDate();
    this.readAccountPrivileges();
    // Seed the session signals from localStorage, then top them up from the
    // backend when the cache is incomplete (old AppService.getGlobals()).
    this.session.refresh();
    this.session.syncGlobalsFromBackend();
    this.checkMessagesLoop();
  }

  ngOnDestroy(): void {
    // Unsubscribe from messages subscription to prevent memory leaks
    if (this.messages_subscription) {
      this.messages_subscription.unsubscribe();
    }
    // Clear all pending shell timers (polling chain, countdown, logout delays) — B3.
    for (const id of this.timers) {
      clearTimeout(id);
    }
    this.timers.clear();
  }

  checkMessagesCookie() {
    // Check if messages cookie has already been checked
    if (this.messages_cookie_checked) return;
    this.messages_cookie_checked = true;

    // Set a timeout to handle the message cookie check asynchronously
    this.scheduleTimer(() => {
      const newMessageCookie = this._doc.cookie.split(';').some(item => item.trim().startsWith('new_message=true'));
      if (newMessageCookie) {
        this.new_message.set(true);
      }
    }, TIMEOUT_DURATION);
  }

  checkMessages() {
    // Prompt 08 (step 7): skip the poll while the tab is hidden — fetching
    // messages nobody can see wastes a request every 60 s per open tab. The
    // loop keeps rescheduling, so polling resumes automatically once the tab
    // is visible again. Browser-only: reached solely from the polling loop
    // that ngOnInit starts behind an isPlatformBrowser guard (prompt 03 B1).
    if (this._doc.hidden) {
      this.checkMessagesLoop();
      return;
    }

    // Reset new message flag
    this.new_message.set(false);

    // Unsubscribe from the previous messages subscription to avoid memory leaks
    this.messages_subscription?.unsubscribe();

    // Subscribe to messages and update the new message flag based on response
    this.messages_subscription = this.sharedService.getMessages().subscribe({
      next: (res) => {
        if (res && isIterable(res)) {
          for (const message of res) {
            if (message.new_message) {
              this.new_message.set(true);
              break;
            }
          }
        }
      },
      error: () => { /* Handle error */ }, // Placeholder for error handling
    });

    // Set up a loop to check messages periodically
    this.checkMessagesLoop();
  }

  checkMessagesLoop() {
    // Set a timeout to call check_messages at regular intervals
    this.scheduleTimer(() => { this.checkMessages(); }, CHECK_MESSAGES_INTERVAL);
  }

  readExpirationDate() {
    // Demo build (prompt 04 F, Option A): the expiration countdown must
    // not run — the demo never logs itself out and the session chip shows a
    // neutral "Demo session" label instead (prompt 06 C).
    if (environment.STATIC) { return; }

    let expirationFromLocalStorage: string | null = null;

    try {
      if (this._doc.defaultView) {
        expirationFromLocalStorage = this._doc.defaultView.localStorage.getItem('expiration');
      }
    } catch (error) {
      console.error('Error reading from localStorage:', error);
    }

    // Cached expiration wins; the countdown component ticks off the signal
    // from here on (no recursive calcExpiration chain any more — prompt 06 A).
    if (typeof expirationFromLocalStorage === 'string') {
      const cached = new Date(expirationFromLocalStorage);
      this.session.expirationTime.set(cached);
      // Mirror the old calcExpiration() first-tick check: a cached expiration
      // already in the past expires the session immediately.
      if (cached.getTime() <= Date.now()) {
        this.expireSession();
      }
      return;
    }

    // B7: AppService.getCookie handles the Django-quoted cookie format and
    // returns null when the cookie is absent — no magic offsets.
    const cookie_expiration = this.appService.getCookie('expiration');

    if (cookie_expiration) {
      try {
        const expiration = new Date(`${cookie_expiration}Z`);

        // If expiration from cookie is in the past, handle session expiration
        if (expiration <= new Date()) {
          this.expireSession();
          return;
        }

        // Set expiration in local storage if available
        if (this._doc.defaultView) {
          try {
            this._doc.defaultView.localStorage.setItem('expiration', expiration.toString());
          } catch (error) {
            console.error('Error writing to localStorage:', error);
          }
        }

        this.session.expirationTime.set(expiration);
      } catch (error) {
        console.error('Error processing expiration date from cookie:', error);
      }
    } else if (cookie_expiration === null) {
      // B7: no expiration cookie at all — the session is expired. An empty
      // cookie value was ignored before and is still ignored.
      this.expireSession();
    }
  }

  readAccountPrivileges() {
    let accountType: string | null = null;

    try {
      if (this._doc.defaultView) {
        accountType = this._doc.defaultView.localStorage.getItem('type');
      }
    } catch (error) {
      console.error('Error reading from localStorage:', error);
    }

    // If account type is found in local storage, return early
    if (typeof accountType === 'string') return;

    // Check cookies for account type and set it in local storage
    // B7: AppService.getCookie replaces the manual substring/slice chain.
    const cookieType = this.appService.getCookie(environment.COOKIE);

    if (cookieType && this._doc.defaultView) {
        try {
          this._doc.defaultView.localStorage.setItem('type', cookieType);
        } catch (error) {
          console.error('Error writing to localStorage:', error);
        }
      }
  }

  expireSession() {
    // Idempotent: readExpirationDate() and the countdown chip's zero-crossing
    // can both arrive here; the expired flow runs exactly once.
    if (this.session.sessionExpired()) { return; }
    this.session.sessionExpired.set(true);

    // Prompt 06 F: a real countdown to the redirect — the shell dialog counts
    // the seconds down and the logout fires at zero. Tracked like every other
    // shell timer (B3).
    const deadline = Date.now() + TIMEOUT_DURATION;
    const tick = () => {
      const remaining = Math.ceil((deadline - Date.now()) / 1000);
      if (remaining <= 0) {
        this.redirect_seconds.set(0);
        this.appService.logoutWrapper();
        return;
      }
      this.redirect_seconds.set(remaining);
      this.scheduleTimer(tick, 1000);
    };
    this.redirect_seconds.set(Math.ceil(TIMEOUT_DURATION / 1000));
    this.scheduleTimer(tick, 1000);
  }

  /** The session chip crossed zero mid-session (topbar → shell). */
  onSessionExpired(): void {
    this.expireSession();
  }

  logout(): void {
    // Start logout process with a delay
    this.logout_started.set(true);
    this.scheduleTimer(() => { this.logout_started.set(false); }, TIMEOUT_DURATION);
    this.appService.logoutWrapper();
  }

  /** Hamburger pressed: toggle the mobile drawer. */
  toggleDrawer(): void {
    this.drawerOpen.update((open) => !open);
  }
}