import { Component, EventEmitter, Input, Output, signal } from '@angular/core';
import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { RouterOutlet } from '@angular/router';
import { of } from 'rxjs';

import { AppComponent } from './app.component';
import { AppComponentCore } from './app.component.core';
import { AppService } from './app.service';
import { SharedService } from './shared/shared.service';
import { SessionService } from './core/session.service';
import { NavStateService } from './core/nav-state.service';
import { SPEC_IMPORTS, registerSolidIconPacks } from './testing/spec-setup';

/**
 * Shell harness for the prompt-06 app component.
 *
 * The previous spec was a definition-only check (rendering the old template
 * needed the whole DI tree). The new shell is orchestrable: the four layout
 * children are stubbed via `overrideComponent` (their own behaviour is
 * covered by `src/app/layout/*.spec.ts`), and the session services are
 * faked so the cookie rules (prompt 03 B7) run deterministically.
 */

@Component({ selector: 'app-notice-host', template: '' })
class StubNoticeHost {}

@Component({ selector: 'app-side-nav', template: '' })
class StubSideNav {
  @Input() newMessage = false;
  @Output() newMessageClicked = new EventEmitter<void>();
}

@Component({ selector: 'app-topbar', template: '' })
class StubTopbar {
  @Input() drawerOpen = false;
  @Input() logoutStarted = false;
  @Output() menuRequested = new EventEmitter<void>();
  @Output() sessionExpired = new EventEmitter<void>();
  @Output() logoutClicked = new EventEmitter<void>();
}

@Component({ selector: 'app-mobile-nav-drawer', template: '' })
class StubMobileNavDrawer {
  @Input() open = false;
  @Input() newMessage = false;
  @Output() closed = new EventEmitter<void>();
  @Output() newMessageClicked = new EventEmitter<void>();
}

class FakeSessionService {
  readonly expirationTime = signal<Date | null>(null);
  readonly sessionExpired = signal(false);
  refresh(): void { }
  syncGlobalsFromBackend(): void { }
}

class FakeNavStateService {
  readonly railCollapsed = signal(false);
  readonly collapsedSections = signal<ReadonlySet<string>>(new Set<string>());
}

class FakeAppService {
  logoutCalls = 0;
  getCookie(name: string): string | null {
    if (name === 'expiration') {
      // Django-style cookie value: ISO timestamp without the timezone
      // suffix — the shell re-appends 'Z' itself (prompt 03 B7).
      return new Date(Date.now() + 60 * 60 * 1000).toISOString().replace('Z', '');
    }
    return null;
  }
  logoutWrapper(): void { this.logoutCalls++; }
}

class FakeSharedService {
  /** Prompt 09: count poll calls so the timer-lifecycle tests can assert on them. */
  getMessagesCalls = 0;
  getMessages() { this.getMessagesCalls++; return of([]); }
}
describe('AppComponent', () => {
  let component: AppComponent;
  let fixture: ComponentFixture<AppComponent>;
  let appService: FakeAppService;
  let session: FakeSessionService;
  let sharedService: FakeSharedService;

  beforeEach(async () => {
    appService = new FakeAppService();
    session = new FakeSessionService();
    sharedService = new FakeSharedService();

    await TestBed.configureTestingModule({
      imports: [AppComponent, ...SPEC_IMPORTS],
      providers: [
        { provide: AppService, useValue: appService },
        { provide: SharedService, useValue: sharedService },
        { provide: SessionService, useValue: session },
        { provide: NavStateService, useValue: new FakeNavStateService() },
      ],
    })
    .overrideComponent(AppComponent, {
      set: {
        imports: [RouterOutlet, StubNoticeHost, StubSideNav, StubTopbar, StubMobileNavDrawer],
      },
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(AppComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => {
    // Destroy the shell so its tracked timers (message polling chain, cookie
    // check, redirect countdown) cannot outlive the spec — the recursive
    // chains used to leak into every later spec (prompt 03 B3 discipline).
    fixture.destroy();
    // The shell seeds these localStorage keys during ngOnInit; keep the
    // shared karma storage clean for the specs that run next.
    const storage = document.defaultView?.localStorage;
    storage?.removeItem('expiration');
    storage?.removeItem('type');
    storage?.removeItem('nav_state');
  });

  it('should create and render the shell skeleton', () => {
    expect(component).toBeTruthy();
    expect(component instanceof AppComponentCore).toBeTrue();

    const el: HTMLElement = fixture.nativeElement;
    // Skip link first, landmarks present, watermark kept.
    expect(el.querySelector('.skip-link')!.getAttribute('href')).toBe('#main');
    expect(el.querySelector('.shell-grid')).toBeTruthy();
    expect(el.querySelector('main#main')).toBeTruthy();
    expect(el.querySelector('#watermark')).toBeTruthy();
    // One navigation region per viewport state — no duplicated menu.
    expect(el.querySelectorAll('app-side-nav').length).toBe(1);
    expect(el.querySelectorAll('app-mobile-nav-drawer').length).toBe(1);
  });

  it('seeds the session from a future expiration cookie and stays unexpired', () => {
    expect(session.sessionExpired()).toBeFalse();
    expect(component.session.expirationTime()).toBeTruthy();
    expect(fixture.nativeElement.querySelector('[role="alertdialog"]')).toBeNull();
  });
  it('shows the expired dialog with a live redirect countdown', () => {
    const topbar = fixture.debugElement
      .query(By.directive(StubTopbar))!.componentInstance as StubTopbar;

    // The chip crossing zero forwards through the topbar output.
    topbar.sessionExpired.emit();
    fixture.detectChanges();

    expect(session.sessionExpired()).toBeTrue();
    const dialog = fixture.nativeElement.querySelector('[role="alertdialog"]');
    expect(dialog).toBeTruthy();
    // The countdown label always quotes the current remaining seconds.
    expect(dialog!.textContent).toContain(String(component.redirect_seconds()));

    // Idempotent: a second expireSession() (e.g. cookie + chip race) keeps
    // exactly one dialog.
    component.expireSession();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelectorAll('[role="alertdialog"]').length).toBe(1);
  });

  it('toggles the drawer from the topbar and back from the drawer', () => {
    const topbar = fixture.debugElement
      .query(By.directive(StubTopbar))!.componentInstance as StubTopbar;
    const drawer = fixture.debugElement
      .query(By.directive(StubMobileNavDrawer))!.componentInstance as StubMobileNavDrawer;

    expect(topbar.drawerOpen).toBeFalse();
    topbar.menuRequested.emit();
    fixture.detectChanges();
    expect(topbar.drawerOpen).toBeTrue();
    expect(drawer.open).toBeTrue();

    // Hamburger again collapses it.
    component.toggleDrawer();
    fixture.detectChanges();
    expect(topbar.drawerOpen).toBeFalse();

    // And the drawer's close output clears the shell signal.
    component.toggleDrawer();
    fixture.detectChanges();
    drawer.closed.emit();
    fixture.detectChanges();
    expect(component.drawerOpen()).toBeFalse();
    expect(drawer.open).toBeFalse();
  });

  it('forwards logout to AppService and flags the spinner', () => {
    const topbar = fixture.debugElement
      .query(By.directive(StubTopbar))!.componentInstance as StubTopbar;

    topbar.logoutClicked.emit();
    expect(appService.logoutCalls).toBe(1);
    expect(component.logout_started()).toBeTrue();
  });

  // Prompt 09 C.3: the shell's recursive timer chains (message polling,
  // redirect countdown) must stop on destroy — "destroying the host before
  // tick throws nothing and writes nothing" (prompt 03 B3 discipline).
  describe('shell timers (prompt 09)', () => {
    /** Pin tab visibility: `checkMessages()` skips the poll while hidden. */
    function withVisibleTab(fn: () => void): void {
      Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
      try { fn(); } finally { Reflect.deleteProperty(document, 'hidden'); }
    }

    it('polls getMessages on the 60 s chain while visible and stops on destroy', fakeAsync(() => {
      withVisibleTab(() => {
        const fx = TestBed.createComponent(AppComponent);
        fx.detectChanges(); // ngOnInit starts the polling chain
        expect(sharedService.getMessagesCalls).toBe(0);

        tick(60_000); // CHECK_MESSAGES_INTERVAL
        expect(sharedService.getMessagesCalls).toBe(1);

        fx.destroy(); // the tracked chain is cleared
        tick(180_000);
        expect(sharedService.getMessagesCalls).toBe(1); // no further polls
      });
    }));

    it('destroying before the first tick throws nothing and fetches nothing', fakeAsync(() => {
      const fx = TestBed.createComponent(AppComponent);
      fx.detectChanges();
      fx.destroy();
      expect(() => tick(300_000)).not.toThrow();
      expect(sharedService.getMessagesCalls).toBe(0);
    }));

    it('stops the redirect countdown on destroy (logoutWrapper never fires)', fakeAsync(() => {
      component.expireSession(); // schedules the 1 s redirect tick chain
      expect(component.redirect_seconds()).toBe(5);
      fixture.destroy();
      expect(() => tick(10_000)).not.toThrow();
      expect(appService.logoutCalls).toBe(0);
    }));
  });
});
