import { Injectable } from '@angular/core';
import { sections, SectionKey } from '../app.sections';
import {
  NavShortcut,
  schedule_shortcuts,
  runsheet_shortcuts,
  facilities_shortcuts,
  profiles_shortcuts,
  global_shortcuts,
  other_shortcuts,
} from '../app.shortcuts';

/**
 * One typed navigation model (prompt 04, cluster D).
 *
 * The sidebar data used to exist in three places: `app.sections.ts` + the five
 * `*_shortcuts` maps (consumed by the desktop *and* mobile sidebar markup in
 * `app.component.html`) and a third copy of the section→shortcut mapping
 * inside `page-header.component.ts`. This module derives the typed model from
 * the *same* two source files — nothing is re-declared — and exposes:
 *
 * - `NAV_SECTIONS`      the five sidebar sections in menu order, each with its
 *                       shortcut items (typed `NavItem`s instead of
 *                       `[path, icon, label]` tuples);
 * - `OTHER_NAV_ITEMS`   the 'other' bucket (main/backups/error/messages) that
 *                       `page-header` looks up but the sidebar does not render;
 * - `NavService.lookup(section, key)` for `page-header`'s icon/title resolution.
 *
 * Prompt 06 builds the visual `SideNavComponent` / `MobileNavDrawerComponent`
 * on top of this model; the existing markup keeps consuming the raw maps until
 * then so this prompt stays free of visual changes.
 *
 * Note on route titles: `app.routes.ts` declares its own `$localize` titles
 * that are *not* all identical to the nav labels (e.g. route "Categories &
 * recipes" vs nav "Categories", route "New experiment sheet" vs nav "New
 * sheet", route "Schedule" vs nav "Live schedule", route "Automation" vs nav
 * "Updates", and `timeline` has no shortcut at all). Driving the route titles
 * from this model would therefore change visible titles and i18n keys, which
 * prompt 04 forbids ("without altering behaviour"); left for a dedicated,
 * explicitly-approved change.
 */

/** A single sidebar/header navigation entry (was `[path, icon, label]`). */
export interface NavItem {
  /** Map key, e.g. `'overview'`, `'new'`, `'messages'`. */
  key: string;
  /** RouterLink target, including the legacy `/.` suffix. */
  path: string;
  /** FontAwesome solid icon name. */
  icon: string;
  /** Localised label. */
  label: string;
  /**
   * Optional privilege gate. Reserved for prompt 06; today no shortcut
   * carries one (privileges are passed to `page-header` separately via
   * `privileges_input`).
   */
  privilege?: string;
}

/** A collapsible sidebar section (was `sections[key]` + its shortcut map). */
export interface NavSection {
  /** Section key used by `page-header`'s `section_input` and the toggle fields. */
  key: string;
  /** FontAwesome solid icon name for the section header. */
  icon: string;
  /** Localised section label. */
  label: string;
  /** Shortcut items in menu order. */
  items: NavItem[];
}

/** Section key → shortcut map, mirroring `page-header.getShortcutsForSection`. */
const SECTION_SHORTCUTS: Record<SectionKey, Record<string, NavShortcut>> = {
  'experiments': runsheet_shortcuts,
  'schedules': schedule_shortcuts,
  'resources': facilities_shortcuts,
  'profiles': profiles_shortcuts,
  'global': global_shortcuts,
};

function toItems(map: Record<string, NavShortcut>): NavItem[] {
  return Object.entries(map).map(([key, [path, icon, label]]) => ({ key, path, icon, label }));
}

/** The five sidebar sections, in menu order, derived from `sections` + the maps. */
export const NAV_SECTIONS: NavSection[] = (Object.keys(sections) as SectionKey[]).map((key) => ({
  key,
  icon: sections[key][0],
  label: sections[key][1],
  items: toItems(SECTION_SHORTCUTS[key]),
}));

/** The 'other' bucket — not a sidebar section, but looked up by `page-header`. */
export const OTHER_NAV_ITEMS: NavItem[] = toItems(other_shortcuts);

@Injectable({ providedIn: 'root' })
export class NavService {
  /** All five sidebar sections in menu order. */
  readonly sections: NavSection[] = NAV_SECTIONS;

  /** Items for the 'other' bucket (main/backups/error/messages). */
  readonly otherItems: NavItem[] = OTHER_NAV_ITEMS;

  /** The section with the given key, or `undefined`. */
  navSection(key: string): NavSection | undefined {
    return this.sections.find((section) => section.key === key);
  }

  /**
   * Resolve the nav item a page renders its header from — replaces
   * `page-header`'s private copy of the section→shortcut mapping.
   * Returns `null` for unknown sections/keys (the old behaviour: no icon or
   * title override, `icon_string` keeps its `'spinner'` default).
   *
   * Returns a shallow *copy*: `NAV_SECTIONS` is module-level shared state, so
   * handing out the live item would let a caller's mutation corrupt the nav
   * model for everyone (the spec's "items are copies" test exposed exactly
   * that under karma's randomized spec order).
   */
  lookup(section: string, key: string): NavItem | null {
    if (section === 'other') {
      const item = this.otherItems.find((item) => item.key === key);
      return item ? { ...item } : null;
    }
    const item = this.navSection(section)?.items.find((item) => item.key === key);
    return item ? { ...item } : null;
  }
}