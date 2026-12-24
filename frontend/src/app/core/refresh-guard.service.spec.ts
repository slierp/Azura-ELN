import { fakeAsync, tick } from '@angular/core/testing';
import { of, Subject } from 'rxjs';
import { RefreshGuardService } from './refresh-guard.service';

// Prompt 04 cluster C: the refresh cooldown / re-entry suppression that replaced
// the per-component `enable_refresh` + setTimeout logic.
describe('RefreshGuardService', () => {
  let guard: RefreshGuardService;

  beforeEach(() => {
    guard = new RefreshGuardService();
  });

  afterEach(() => {
    guard.ngOnDestroy();
  });

  it('starts cooled down (refresh enabled)', () => {
    expect(guard.cooledDown()).toBe(true);
  });

  it('run() disables the control while in flight, then re-enables after the cooldown', fakeAsync(() => {
    let completed = false;
    guard.run(of('data')).subscribe({ complete: () => { completed = true; } });
    expect(completed).toBe(true); // of() completes synchronously
    expect(guard.cooledDown()).toBe(false); // now cooling down
    tick(RefreshGuardService.COOLDOWN_MS - 1);
    expect(guard.cooledDown()).toBe(false);
    tick(1);
    expect(guard.cooledDown()).toBe(true);
  }));

  it('run() keeps the control disabled until an in-flight request completes', () => {
    const subject = new Subject<string>();
    guard.run(subject).subscribe();
    expect(guard.cooledDown()).toBe(false); // in flight
    subject.complete();
    // still cooling down after completion
    expect(guard.cooledDown()).toBe(false);
  });

  it('run() suppresses re-entry while not cooled down (returns EMPTY)', () => {
    guard.lock(5000);
    expect(guard.cooledDown()).toBe(false);
    let nextCalled = false;
    guard.run(of('data')).subscribe({ next: () => { nextCalled = true; } });
    expect(nextCalled).toBe(false); // suppressed — no second request
  });

  it('lock() disables for the given ms then re-enables', fakeAsync(() => {
    guard.lock(3000);
    expect(guard.cooledDown()).toBe(false);
    tick(2999);
    expect(guard.cooledDown()).toBe(false);
    tick(1);
    expect(guard.cooledDown()).toBe(true);
  }));

  it('ngOnDestroy cancels a pending cooldown', fakeAsync(() => {
    guard.lock(5000);
    guard.ngOnDestroy();
    expect(() => tick(5000)).not.toThrow();
  }));
});