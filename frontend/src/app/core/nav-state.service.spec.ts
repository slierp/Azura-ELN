import { DOCUMENT } from '@angular/common';
import { TestBed } from '@angular/core/testing';
import { NavStateService } from './nav-state.service';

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

function configure(doc: Partial<Document>): NavStateService {
  TestBed.configureTestingModule({
    providers: [{ provide: DOCUMENT, useValue: doc }],
  });
  return TestBed.inject(NavStateService);
}

describe('NavStateService', () => {
  afterEach(() => {
    TestBed.resetTestingModule();
  });

  it('defaults to an expanded sidebar that is not rail-collapsed', () => {
    const service = configure({});
    expect(service.railCollapsed()).toBeFalse();
    expect(service.collapsedSections().size).toBe(0);
    expect(service.isSectionCollapsed('profiles')).toBeFalse();
  });

  it('toggles a section and persists the collapsed keys', () => {
    const storage = fakeStorage();
    const service = configure({ defaultView: { localStorage: storage } as unknown as Window & typeof globalThis });

    service.toggleSection('profiles');
    expect(service.isSectionCollapsed('profiles')).toBeTrue();

    service.toggleSection('profiles');
    expect(service.isSectionCollapsed('profiles')).toBeFalse();
    expect(JSON.parse(storage._data[NavStateService.STORAGE_KEY])).toEqual({ rail: false, collapsed: [] });
  });

  it('toggles the rail and persists it', () => {
    const storage = fakeStorage();
    const service = configure({ defaultView: { localStorage: storage } as unknown as Window & typeof globalThis });

    service.toggleRail();
    expect(service.railCollapsed()).toBeTrue();
    expect(JSON.parse(storage._data[NavStateService.STORAGE_KEY]).rail).toBeTrue();
  });

  it('restores persisted state on construction', () => {
    const storage = fakeStorage({
      [NavStateService.STORAGE_KEY]: JSON.stringify({ rail: true, collapsed: ['global', 'schedules'] }),
    });
    const service = configure({ defaultView: { localStorage: storage } as unknown as Window & typeof globalThis });

    expect(service.railCollapsed()).toBeTrue();
    expect(service.isSectionCollapsed('global')).toBeTrue();
    expect(service.isSectionCollapsed('schedules')).toBeTrue();
    expect(service.isSectionCollapsed('profiles')).toBeFalse();
  });

  it('falls back to defaults on corrupt storage', () => {
    const storage = fakeStorage({ [NavStateService.STORAGE_KEY]: 'not json{' });
    const service = configure({ defaultView: { localStorage: storage } as unknown as Window & typeof globalThis });

    expect(service.railCollapsed()).toBeFalse();
    expect(service.collapsedSections().size).toBe(0);
  });

  it('is a no-op without defaultView (SSR/prerender, B1)', () => {
    const service = configure({ defaultView: undefined });
    expect(() => service.toggleRail()).not.toThrow();
    expect(service.railCollapsed()).toBeTrue();
  });

  it('expandRailAndOpen un-collapses the rail and opens the section', () => {
    const storage = fakeStorage({
      [NavStateService.STORAGE_KEY]: JSON.stringify({ rail: true, collapsed: ['profiles'] }),
    });
    const service = configure({ defaultView: { localStorage: storage } as unknown as Window & typeof globalThis });

    service.expandRailAndOpen('profiles');
    expect(service.railCollapsed()).toBeFalse();
    expect(service.isSectionCollapsed('profiles')).toBeFalse();
  });
});