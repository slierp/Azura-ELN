import { Component, Inject, OnDestroy, OnInit, DOCUMENT, ChangeDetectionStrategy, PLATFORM_ID, inject } from '@angular/core';
import { RouterOutlet, RouterLink } from '@angular/router';
import { environment } from './app.environment';

import { AppService } from './app.service';
import { tooltips, navfields, extrafields, languages, buttonfields, routefields } from './app.enums';
import { NgClass, isPlatformBrowser } from '@angular/common';
import { TooltipDirective } from './ui/tooltip.directive';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { Subscription } from 'rxjs';
import { SharedService } from './shared/shared.service';
import { SessionService } from './core/session.service';
import { schedule_shortcuts, runsheet_shortcuts, facilities_shortcuts, profiles_shortcuts, global_shortcuts } from './app.shortcuts';
import { sections } from './app.sections';
import { NotificationFeedComponent } from './ui/notification-feed.component';

const TIMEOUT_DURATION = 5000;
const TOPBAR_CLOSE_DELAY = 100;
const EXPIRATION_UPDATE_INTERVAL = 60 * 1000;
const CHECK_MESSAGES_INTERVAL = 60 * 1000;

function isIterable(obj: any): obj is Iterable<any> {
  return obj != null && typeof obj[Symbol.iterator] === 'function';
}

@Component({
    selector: 'app-root',
    imports: [RouterOutlet, RouterLink, NgClass, TooltipDirective, FontAwesomeModule, NotificationFeedComponent],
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
  cookie_string = environment.COOKIE + '=';
  // Session globals (locale/timezone/type/fileserver) live in SessionService
  // (prompt 04, cluster B); the shell only seeds them at startup.
  private readonly session = inject(SessionService);
  session_expired: boolean = false;
  tooltips = tooltips;
  navfields = navfields;
  extrafields = extrafields;
  languages = languages;
  buttonfields = buttonfields;
  routefields = routefields;
  schedule_shortcuts = Object.values(schedule_shortcuts);
  runsheet_shortcuts = Object.values(runsheet_shortcuts);
  facilities_shortcuts = Object.values(facilities_shortcuts);
  profiles_shortcuts = Object.values(profiles_shortcuts);
  global_shortcuts = Object.values(global_shortcuts);
  sections = sections;
  topBarActive: boolean = false;
  toggle_runsheets: boolean = false;
  toggle_scheduling: boolean = false;
  toggle_resources: boolean = false;
  toggle_profiles: boolean = false;
  toggle_languages: boolean = false;
  toggle_global: boolean = false;
  toggle_backups: boolean = false;
  logout_started: boolean = false;
  expiration: Date = new Date();
  expiration_str: string = '08:00';
  expiration_running: boolean = false;

  new_message: boolean = false;
  messages_cookie_checked: boolean = false;
  messages_subscription: Subscription | null = null;
  refresh_loop_started: boolean = false;

  // Every shell timer (message polling chain, expiration countdown, logout/topbar
  // delays) is tracked so ngOnDestroy can clear it — the recursive setTimeout chains
  // used to outlive the shell (prompt 03 B3).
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
        this.new_message = true;
      }
    }, TIMEOUT_DURATION);
  }

  checkMessages() {
    // Reset new message flag
    this.new_message = false;

    // Unsubscribe from the previous messages subscription to avoid memory leaks
    this.messages_subscription?.unsubscribe();
    
    // Subscribe to messages and update the new message flag based on response
    this.messages_subscription = this.sharedService.getMessages().subscribe({
      next: (res) => {
        if (res && isIterable(res)) {
          for (const message of res) {
            if (message.new_message) {
              this.new_message = true;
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
    // not run — this replaces the former app.component.static.ts no-op
    // override, so the demo never logs itself out.
    if (environment.STATIC) { return; }

    let expirationFromLocalStorage: string | null = null;

    try {
      if (this._doc.defaultView) {
        expirationFromLocalStorage = this._doc.defaultView.localStorage.getItem('expiration');
      }
    } catch (error) { 
      console.error('Error reading from localStorage:', error);
    }

    // If expiration is found in local storage and not already running, set it and start calculation
    if (typeof expirationFromLocalStorage === 'string' && !this.expiration_running) {
      this.expiration = new Date(expirationFromLocalStorage);
      this.calcExpiration();
    } else {
      // B7: AppService.getCookie handles the Django-quoted cookie format and
      // returns null when the cookie is absent — no magic offsets.
      const cookie_expiration = this.appService.getCookie('expiration');

      if (cookie_expiration) {
        try {
          this.expiration = new Date(`${cookie_expiration}Z`);
          const now = new Date();

          // If expiration from cookie is in the past, handle session expiration
          if (this.expiration <= now) {
            this.expireSession();
            return;
          }

          // Set expiration in local storage if available
          if (this._doc.defaultView) {
            try {
              this._doc.defaultView.localStorage.setItem('expiration', this.expiration.toString());
            } catch (error) { 
              console.error('Error writing to localStorage:', error);
            }
          }

          // Start calculating expiration if not already running
          if (!this.expiration_running) {
            this.calcExpiration();
          }
        } catch (error) {
          console.error('Error processing expiration date from cookie:', error);
        }
      } else if (cookie_expiration === null) {
        // B7: no expiration cookie at all — the session is expired. An empty
        // cookie value was ignored before and is still ignored.
        this.expiration_str = extrafields.expired_s;
        this.expireSession();
      }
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
    // Set session expired flag and start a timeout to log out the user
    this.session_expired = true;
    this.scheduleTimer(() => { this.appService.logoutWrapper(); }, TIMEOUT_DURATION);
  }

  logout(): void {
    // Start logout process with a delay
    this.logout_started = true;
    this.scheduleTimer(() => { this.logout_started = false; }, TIMEOUT_DURATION);
    this.appService.logoutWrapper();
  }

  toggleTopBar() {
    // Toggle the top bar active state
    this.topBarActive = !this.topBarActive;
  }

  closeTopBar() {
    // Close the top bar after a delay
    this.scheduleTimer(() => { this.topBarActive = false; }, TOPBAR_CLOSE_DELAY);
  }

  calcExpiration() {
    // Start expiration calculation and set running flag
    this.expiration_running = true;

    const diff = this.expiration.getTime() - new Date().getTime();

    if (diff < 0) {
      // If expiration time has passed, handle session expiration
      this.expiration_str = extrafields.expired_s;
      this.expireSession();
      return;
    }

    const hours = Math.floor(diff / (60 * 60 * 1000));
    const minutes = Math.floor((diff - (hours * (60 * 60 * 1000))) / (60 * 1000));

    // Format expiration string with leading zeros if necessary
    const hours_prefix = hours > 9 ? '' : '0';
    const minutes_prefix = minutes > 9 ? '' : '0';

    this.expiration_str = `${hours_prefix}${hours}:${minutes_prefix}${minutes}`;

    // Set a timeout to continue calculating expiration
    this.scheduleTimer(() => { this.calcExpiration(); }, EXPIRATION_UPDATE_INTERVAL);
  }
}
