import { Injectable, Inject, DOCUMENT, signal } from '@angular/core';

/**
 * Persisted sidebar state for the prompt-06 shell: per-section collapse flags
 * and the icon-rail toggle, stored under the `nav_state` localStorage key.
 *
 * Browser-guarded exactly like the rest of the session storage (prompt 03
 * B1): during SSR/prerender `document.defaultView` exists (domino) but has no
 * `localStorage`, so the signals keep their defaults and nothing is written.
 */
@Injectable({ providedIn: 'root' })
export class NavStateService {
  /** localStorage key for the persisted shell state. */
  static readonly STORAGE_KEY = 'nav_state';

  /** Icon-rail collapsed (sidebar 260 px ↔ 68 px). */
  readonly railCollapsed = signal<boolean>(false);
  /** Keys of the *collapsed* sections; sections absent from the set are open. */
  readonly collapsedSections = signal<ReadonlySet<string>>(new Set<string>());

  constructor(@Inject(DOCUMENT) private _doc: Document) {
    this.load();
  }

  isSectionCollapsed(key: string): boolean {
    return this.collapsedSections().has(key);
  }

  toggleSection(key: string): void {
    const next = new Set(this.collapsedSections());
    if (next.has(key)) {
      next.delete(key);
    } else {
      next.add(key);
    }
    this.collapsedSections.set(next);
    this.persist();
  }

  toggleRail(): void {
    this.railCollapsed.set(!this.railCollapsed());
    this.persist();
  }

  /** Rail collapse plus a forced-open section (rail icons click-through). */
  expandRailAndOpen(key: string): void {
    this.railCollapsed.set(false);
    if (this.collapsedSections().has(key)) {
      this.collapsedSections.set(
        new Set([...this.collapsedSections()].filter((section) => section !== key)),
      );
    }
    this.persist();
  }

  private load(): void {
    const storage = this._doc.defaultView?.localStorage;
    if (!storage) { return; }
    try {
      const raw = storage.getItem(NavStateService.STORAGE_KEY);
      if (!raw) { return; }
      const parsed = JSON.parse(raw) as { rail?: unknown; collapsed?: unknown };
      this.railCollapsed.set(parsed.rail === true);
      const collapsed = Array.isArray(parsed.collapsed)
        ? parsed.collapsed.filter((key): key is string => typeof key === 'string')
        : [];
      this.collapsedSections.set(new Set(collapsed));
    } catch (error) {
      // Corrupt or unavailable storage: fall back to the defaults.
      console.error('Error reading nav state from localStorage:', error);
    }
  }

  private persist(): void {
    const storage = this._doc.defaultView?.localStorage;
    if (!storage) { return; }
    try {
      const state = {
        rail: this.railCollapsed(),
        collapsed: [...this.collapsedSections()],
      };
      storage.setItem(NavStateService.STORAGE_KEY, JSON.stringify(state));
    } catch (error) {
      console.error('Error writing nav state to localStorage:', error);
    }
  }
}