import { TestBed } from '@angular/core/testing';
import { NoticeService, NoticeState, errorDetail } from './notice.service';
import { apiresponses } from '../app.enums';

describe('NoticeService', () => {
  let service: NoticeService;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    service = TestBed.inject(NoticeService);
  });

  it('should be created', () => {
    expect(service).toBeTruthy();
  });

  it('should start in the empty state', () => {
    let latest: NoticeState | undefined;
    service.state$.subscribe((s) => (latest = s));
    expect(latest).toEqual({ active: false, kind: 'failure', message: '' });
  });

  it('should show a failure notice', () => {
    let latest: NoticeState | undefined;
    service.state$.subscribe((s) => (latest = s));
    service.show_failure('boom');
    expect(latest).toEqual({ active: true, kind: 'failure', message: 'boom' });
  });

  it('should auto-clear a failure notice after the timeout', () => {
    jasmine.clock().install();
    try {
      let latest: NoticeState | undefined;
      service.state$.subscribe((s) => (latest = s));
      service.show_failure('boom', 1000);
      expect(latest?.active).toBeTrue();
      jasmine.clock().tick(999);
      expect(latest?.active).toBeTrue();
      jasmine.clock().tick(1);
      expect(latest?.active).toBeFalse();
    } finally {
      jasmine.clock().uninstall();
    }
  });

  it('should show a sticky success notice', () => {
    jasmine.clock().install();
    try {
      let latest: NoticeState | undefined;
      service.state$.subscribe((s) => (latest = s));
      service.show_success();
      expect(latest).toEqual({ active: true, kind: 'success', message: '' });
      // Success notices never auto-clear.
      jasmine.clock().tick(60000);
      expect(latest?.active).toBeTrue();
    } finally {
      jasmine.clock().uninstall();
    }
  });

  it('should delay a success notice when asked', () => {
    jasmine.clock().install();
    try {
      let latest: NoticeState | undefined;
      service.state$.subscribe((s) => (latest = s));
      service.show_success_after(500);
      expect(latest?.active).toBeFalse();
      jasmine.clock().tick(499);
      expect(latest?.active).toBeFalse();
      jasmine.clock().tick(1);
      expect(latest?.active).toBeTrue();
    } finally {
      jasmine.clock().uninstall();
    }
  });

  it('should reset to the empty state on clear()', () => {
    let latest: NoticeState | undefined;
    service.state$.subscribe((s) => (latest = s));
    service.show_failure('boom', 5000);
    expect(latest?.active).toBeTrue();
    service.clear();
    expect(latest?.active).toBeFalse();
  });
});

describe('errorDetail', () => {
  it('should return the backend detail when present', () => {
    expect(errorDetail({ error: { detail: 'nope' } })).toEqual('nope');
  });

  it('should fall back to the no-response message for malformed errors', () => {
    expect(errorDetail(undefined)).toEqual(apiresponses.noresponse);
    expect(errorDetail('some string')).toEqual(apiresponses.noresponse);
    expect(errorDetail({})).toEqual(apiresponses.noresponse);
  });
});