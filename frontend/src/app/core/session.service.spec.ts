import { DOCUMENT } from '@angular/common';
import { TestBed } from '@angular/core/testing';
import { environment } from '../app.environment';
import { AppService } from '../app.service';
import { SessionService } from './session.service';

/** Minimal localStorage stand-in backed by a plain object. */
function fakeStorage(initial: Record<string, string> = {}): Storage & { _data: Record<string, string> } {
  const data = { ...initial };
  return {
    _data: data,
    getItem: (key: string) => (key in data ? data[key] : null),
    setItem: (key: string, value: string) => { data[key] = String(value); },
    removeItem: (key: string) => { delete data[key]; },
    clear: () => { for (const key of Object.keys(data)) { delete data[key]; } },
    key: (index: number) => Object.keys(data)[index] ?? null,
    get length() { return Object.keys(data).length; },
  };
}

describe('SessionService', () => {
  let service: SessionService;

  function configure(doc: Partial<Document>): SessionService {
    TestBed.configureTestingModule({
      providers: [
        { provide: DOCUMENT, useValue: doc },
        { provide: AppService, useValue: { getBackendURL: () => 'http://localhost:8000/api' } },
      ],
    });
    return TestBed.inject(SessionService);
  }

  afterEach(() => {
    TestBed.resetTestingModule();
  });

  it('defaults to the en-GB/Amsterdam session without privileges', () => {
    service = configure({});
    expect(service.locale()).toBe('en-GB');
    expect(service.timezone()).toBe('Europe/Amsterdam');
    expect(service.type()).toBe(environment.COOKIE_VALUE);
    expect(service.isStaff()).toBeFalse();
    expect(service.isAdmin()).toBeFalse();
    expect(service.canEdit()).toBeFalse();
  });

  it('derives staff/admin/canEdit from the privilege cookie value', () => {
    service = configure({});
    service.type.set(environment.COOKIE_VALUE_STAFF);
    expect(service.isStaff()).toBeTrue();
    expect(service.isAdmin()).toBeFalse();
    expect(service.canEdit()).toBeTrue();

    service.type.set(environment.COOKIE_VALUE_ADMIN);
    expect(service.isStaff()).toBeFalse();
    expect(service.isAdmin()).toBeTrue();
    expect(service.canEdit()).toBeTrue();
  });

  it('refresh() reads cached globals from localStorage', () => {
    const storage = fakeStorage({
      locale: 'en-US',
      timezone: 'America/New_York',
      type: environment.COOKIE_VALUE_ADMIN,
      fileserver_path: 'http://files.example/',
    });
    service = configure({ defaultView: { localStorage: storage } as unknown as Window & typeof globalThis });
    service.refresh();

    expect(service.locale()).toBe('en-US');
    expect(service.timezone()).toBe('America/New_York');
    expect(service.isAdmin()).toBeTrue();
    expect(service.canEdit()).toBeTrue();
    expect(service.fileserverPath()).toBe('http://files.example/');
  });

  it('refresh() keeps defaults when localStorage is empty', () => {
    const storage = fakeStorage();
    service = configure({ defaultView: { localStorage: storage } as unknown as Window & typeof globalThis });
    service.refresh();

    expect(service.locale()).toBe('en-GB');
    expect(service.timezone()).toBe('Europe/Amsterdam');
    expect(service.canEdit()).toBeFalse();
  });

  it('refresh() accepts an empty fileserver_path string (runsheets behaviour)', () => {
    const storage = fakeStorage({ fileserver_path: '' });
    service = configure({ defaultView: { localStorage: storage } as unknown as Window & typeof globalThis });
    service.refresh();

    expect(service.fileserverPath()).toBe('');
  });

  it('refresh() is a no-op without defaultView (SSR/prerender, B1)', () => {
    service = configure({ defaultView: undefined });
    expect(() => service.refresh()).not.toThrow();
    expect(service.locale()).toBe('en-GB');
  });

  it('refresh() does not crash when defaultView has no localStorage (domino)', () => {
    service = configure({ defaultView: {} as unknown as Window & typeof globalThis });
    expect(() => service.refresh()).not.toThrow();
    expect(service.canEdit()).toBeFalse();
  });
});