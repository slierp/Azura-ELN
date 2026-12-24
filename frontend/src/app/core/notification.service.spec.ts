import { fakeAsync, tick } from '@angular/core/testing';
import { NotificationService } from './notification.service';

// Prompt 04 cluster C: the central CRUD-feedback spine. These specs verify the
// state transitions, the auto-dismiss timing, the capped stack and the
// destroy-safe timer handling that replaced the per-component flag timers.
describe('NotificationService', () => {
  let service: NotificationService;

  beforeEach(() => {
    service = new NotificationService();
  });

  afterEach(() => {
    service.ngOnDestroy();
  });

  it('starts empty', () => {
    expect(service.notifications().length).toBe(0);
  });

  it('success() queues a success notice', () => {
    service.success('saved');
    const list = service.notifications();
    expect(list.length).toBe(1);
    expect(list[0].kind).toBe('success');
    expect(list[0].message).toBe('saved');
  });

  it('fail() queues an error notice and info() an info notice', () => {
    service.fail('oops');
    service.info('note');
    expect(service.notifications().map(n => n.kind)).toEqual(['error', 'info']);
  });

  it('auto-dismisses after the given duration', fakeAsync(() => {
    service.success('saved', 3000);
    expect(service.notifications().length).toBe(1);
    tick(2999);
    expect(service.notifications().length).toBe(1);
    tick(1);
    expect(service.notifications().length).toBe(0);
  }));

  it('defaults to AUTO_DISMISS_MS (the old directive timing)', fakeAsync(() => {
    service.info('note');
    tick(NotificationService.AUTO_DISMISS_MS - 1);
    expect(service.notifications().length).toBe(1);
    tick(1);
    expect(service.notifications().length).toBe(0);
  }));

  it('dismiss(id) removes immediately and cancels the pending timer', fakeAsync(() => {
    service.success('saved', 5000);
    const id = service.notifications()[0].id;
    service.dismiss(id);
    expect(service.notifications().length).toBe(0);
    tick(5000); // the cancelled timer must not throw or re-add
    expect(service.notifications().length).toBe(0);
  }));

  it('caps the visible stack at MAX_VISIBLE, keeping the newest', () => {
    for (let i = 0; i < 5; i++) {
      service.info('n' + i);
    }
    const list = service.notifications();
    expect(list.length).toBe(NotificationService.MAX_VISIBLE);
    expect(list[list.length - 1].message).toBe('n4');
    expect(list[0].message).toBe('n2');
  });

  it('clear() empties the stack and cancels all timers', fakeAsync(() => {
    service.success('a', 5000);
    service.fail('b', 5000);
    service.clear();
    expect(service.notifications().length).toBe(0);
    tick(5000);
    expect(service.notifications().length).toBe(0);
  }));

  it('is destroy-safe: ngOnDestroy cancels pending timers', fakeAsync(() => {
    service.success('saved', 5000);
    service.ngOnDestroy();
    expect(service.notifications().length).toBe(0);
    expect(() => tick(5000)).not.toThrow();
  }));
});