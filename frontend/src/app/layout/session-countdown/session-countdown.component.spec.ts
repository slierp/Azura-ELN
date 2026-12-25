import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { extrafields } from '../../app.enums';
import { SessionService } from '../../core/session.service';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

import { SessionCountdownComponent } from './session-countdown.component';

describe('SessionCountdownComponent', () => {
  let component: SessionCountdownComponent;
  let fixture: ComponentFixture<SessionCountdownComponent>;
  let session: SessionService;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SessionCountdownComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    session = TestBed.inject(SessionService);
    session.expirationTime.set(null);
    session.sessionExpired.set(false);

    fixture = TestBed.createComponent(SessionCountdownComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => {
    fixture.destroy(); // stop the chip's tracked interval (prompt 09)
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('stays hidden while no expiration is resolved (non-demo build)', () => {
    expect(component.visible()).toBeFalse();
    expect(fixture.nativeElement.querySelector('.session-chip')).toBeNull();
  });

  it('formats remaining time as HH:MM and warns under the thresholds', () => {
    session.expirationTime.set(new Date(Date.now() + 60 * 60 * 1000)); // 1 h
    fixture.detectChanges();
    expect(component.state()).toBe('normal');
    expect(component.label()).toMatch(/^\d{2}:\d{2}$/);

    session.expirationTime.set(new Date(Date.now() + 10 * 60 * 1000)); // 10 min
    fixture.detectChanges();
    expect(component.state()).toBe('warning');

    session.expirationTime.set(new Date(Date.now() + 2 * 60 * 1000)); // 2 min
    fixture.detectChanges();
    expect(component.state()).toBe('danger');
    expect(fixture.nativeElement.querySelector('.session-chip').getAttribute('data-state')).toBe('danger');
  });

  it('shows the expired label once the session is expired', () => {
    session.sessionExpired.set(true);
    fixture.detectChanges();

    expect(component.state()).toBe('expired');
    expect(component.label()).toBe(extrafields.expired_s);
    expect(component.visible()).toBeTrue();
  });

  it('emits expired when a tick crosses a passed expiration', () => {
    session.expirationTime.set(new Date(Date.now() - 1000));
    fixture.detectChanges();

    let fired = 0;
    component.expired.subscribe(() => fired++);

    // One manual tick (the chip's own interval is a tracked, zone-managed
    // timer; driving it directly keeps the spec deterministic).
    component['tick']();
    expect(fired).toBe(1);
  });

  // Prompt 09 C.3: the chip's tracked interval must be cleared on destroy —
  // no callback can fire against a detached component (prompt 03 B3).
  it('clears its interval on destroy and emits nothing afterwards', fakeAsync(() => {
    session.expirationTime.set(new Date(Date.now() - 1000)); // already passed
    const fx = TestBed.createComponent(SessionCountdownComponent);
    const chip = fx.componentInstance;
    fx.detectChanges(); // ngOnInit schedules the tick interval
    expect(chip['timer']).toBeTruthy();

    let fired = 0;
    chip.expired.subscribe(() => fired++);

    fx.destroy(); // ngOnDestroy clears the interval
    expect(chip['timer']).toBeNull();

    // Advancing the fake clock past TICK_MS must not run the cleared interval.
    expect(() => tick(60_000)).not.toThrow();
    expect(fired).toBe(0);
  }));
});