import { NavService, NAV_SECTIONS, OTHER_NAV_ITEMS } from './nav.service';
import { sections, NavSectionFields } from '../app.sections';
import { NavShortcut, schedule_shortcuts, runsheet_shortcuts, facilities_shortcuts, profiles_shortcuts, global_shortcuts, other_shortcuts } from '../app.shortcuts';

describe('NavService (prompt 04 cluster D — typed nav model)', () => {
  const nav = new NavService();

  const SECTION_MAPS: Record<string, Record<string, NavShortcut>> = {
    'experiments': runsheet_shortcuts,
    'schedules': schedule_shortcuts,
    'resources': facilities_shortcuts,
    'profiles': profiles_shortcuts,
    'global': global_shortcuts,
  };
  // `sections` is a literal-key Record (templates dot-access it); widen for
  // the string-keyed lookups this spec does.
  const SECTION_FIELDS = sections as Record<string, NavSectionFields>;

  it('derives the five sidebar sections from `sections`, in menu order', () => {
    expect(NAV_SECTIONS.map((s) => s.key)).toEqual(['experiments', 'schedules', 'resources', 'profiles', 'global']);
    for (const section of NAV_SECTIONS) {
      expect(section.icon).toBe(SECTION_FIELDS[section.key][0]);
      expect(section.label).toBe(SECTION_FIELDS[section.key][1]);
    }
  });

  it('derives every section item from its shortcut map (keys, order, fields)', () => {
    for (const section of NAV_SECTIONS) {
      const map = SECTION_MAPS[section.key];
      expect(section.items.map((item) => item.key)).toEqual(Object.keys(map));
      for (const item of section.items) {
        const [path, icon, label] = map[item.key];
        expect({ path: item.path, icon: item.icon, label: item.label }).toEqual({ path, icon, label });
      }
    }
  });

  it('keeps the legacy `/.` suffixes on shortcut paths', () => {
    expect(nav.lookup('experiments', 'sheets')!.path).toBe('/experiments/sheets/.');
    expect(nav.lookup('schedules', 'schedule')!.path).toBe('/schedules/schedule/.');
    expect(nav.lookup('profiles', 'profile')!.path).toBe('/profile-settings/.');
    expect(nav.lookup('other', 'main')!.path).toBe('/.');
  });

  it('derives the `other` bucket from other_shortcuts', () => {
    expect(OTHER_NAV_ITEMS.map((item) => item.key)).toEqual(Object.keys(other_shortcuts));
    expect(nav.otherItems).toBe(OTHER_NAV_ITEMS);
  });

  it('lookup() resolves known section/key pairs to the same data page-header used', () => {
    const overview = nav.lookup('resources', 'overview');
    expect(overview).toBeTruthy();
    expect(overview!.icon).toBe('magnifying-glass');
    expect(overview!.label).toBe(facilities_shortcuts['overview'][2]);
    expect(nav.lookup('other', 'messages')!.icon).toBe('message');
    expect(nav.lookup('global', 'guide')!.path).toBe('/user-guide/.');
  });

  it('lookup() returns null for unknown sections, unknown keys and empty strings', () => {
    expect(nav.lookup('nope', 'overview')).toBeNull();
    expect(nav.lookup('resources', 'nope')).toBeNull();
    expect(nav.lookup('', '')).toBeNull();
    expect(nav.lookup('other', 'nope')).toBeNull();
  });

  it('items are copies — mutating one does not touch the source maps', () => {
    const item = nav.lookup('experiments', 'new')!;
    item.path = '/tampered';
    expect(runsheet_shortcuts['new'][0]).toBe('/experiments/new-sheet/.');
  });

  it('navSection() finds sections by key and returns undefined otherwise', () => {
    expect(nav.navSection('profiles')!.items.length).toBe(Object.keys(profiles_shortcuts).length);
    expect(nav.navSection('nope')).toBeUndefined();
  });
});