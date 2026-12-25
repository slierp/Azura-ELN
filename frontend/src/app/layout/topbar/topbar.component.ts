import { ChangeDetectionStrategy, Component, HostListener, Input, computed, inject, output, signal } from '@angular/core';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { filter, map, startWith } from 'rxjs';
import { toSignal } from '@angular/core/rxjs-interop';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { NavService } from '../../core/nav.service';
import { LanguageService } from '../../core/language.service';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { SessionCountdownComponent } from '../session-countdown/session-countdown.component';
import { extrafields, languages, routefields, shellfields } from '../../app.enums';

/** One breadcrumb crumb; `current` crumbs carry `aria-current="page"`. */
export interface NavCrumb {
  label: string;
  /** RouterLink target when the crumb links somewhere. */
  path?: string;
  current?: boolean;
}

/**
 * App topbar (prompt 06 C): breadcrumbs derived from `NavService` + the
 * activated route, the session chip, the language menu (`LanguageService`,
 * `aria-current="true"` on the active locale), the profile link and logout as
 * a single icon button.
 *
 * Below the desktop breakpoint it collapses to hamburger + page title +
 * session chip; language/profile/logout move into an overflow menu. The
 * hamburger is the drawer's trigger (`aria-expanded` / `aria-controls`).
 */
@Component({
  selector: 'app-topbar',
  imports: [RouterLink, FontAwesomeModule, TooltipDirective, SessionCountdownComponent],
  templateUrl: './topbar.component.html',
  styleUrl: './topbar.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TopbarComponent {
  private readonly nav = inject(NavService);
  private readonly language = inject(LanguageService);
  private readonly router = inject(Router);

  /** Drawer open state, owned by the shell (for the hamburger's aria-expanded). */
  @Input() drawerOpen = false;
  /** Logout spinner state owned by the shell. */
  @Input() logoutStarted = false;

  /** Hamburger pressed — the shell opens the drawer. */
  readonly menuRequested = output<void>();
  /** The countdown crossed zero — the shell runs its expired-session flow. */
  readonly sessionExpired = output<void>();
  /** Logout icon button pressed. */
  readonly logoutClicked = output<void>();

  readonly shellfields = shellfields;
  readonly profileLabel = routefields.profile;
  readonly logoutLabel = extrafields.logout;
  readonly languageLabel = languages.languages;
  /** Element access needs a string index signature under strictTemplates. */
  readonly languageNames: Record<string, string> = languages;
  readonly languageCodes: readonly string[] = this.language.codes;
  /** Locale of the current URL; switching locales reloads the page, so this
   *  only needs to be resolved once per component lifetime. */
  readonly currentLocale = this.language.currentLocale();

  readonly languageMenuOpen = signal(false);
  readonly overflowOpen = signal(false);

  /** Current router URL (locale-prefix free), replayed for every navigation. */
  private readonly routerUrl = toSignal(
    this.router.events.pipe(
      filter((event) => event instanceof NavigationEnd),
      map(() => this.router.url),
      startWith(this.router.url),
    ),
    // `startWith` guarantees a synchronous first emission.
    { requireSync: true },
  );

  readonly crumbs = computed<NavCrumb[]>(() => this.buildCrumbs(this.normalizeUrl(this.routerUrl())));

  /** Mobile page title: the last (current) crumb's label. */
  readonly pageTitle = computed<string>(() => {
    const crumbs = this.crumbs();
    return crumbs.length ? crumbs[crumbs.length - 1].label : '';
  });

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.closeMenus();
  }

  closeMenus(): void {
    this.languageMenuOpen.set(false);
    this.overflowOpen.set(false);
  }

  /** Locale links are plain hrefs (full page load across locale builds). */
  onLanguageChosen(): void {
    this.closeMenus();
  }

  /** Strip a locale prefix if one is present; the root URL is `'/'`. */
  private normalizeUrl(url: string): string {
    const segments = url.split('/').filter((segment) => segment !== '');
    if (segments.length && this.languageCodes.includes(segments[0])) {
      segments.shift();
    }
    return segments.length ? `/${segments.join('/')}` : '/';
  }

  /**
   * Breadcrumbs: home crumb always, then section → page when the URL matches a
   * nav item (exact, then prefix — detail routes like `/experiments/sheet/123/.`
   * roll up to their list page's entry). Unmatched URLs keep just the home
   * crumb marked current.
   */
  private buildCrumbs(url: string): NavCrumb[] {
    const home = this.nav.lookup('other', 'main');
    if (!home) { return []; }

    for (const section of this.nav.sections) {
      const item = section.items.find((candidate) => candidate.path === url);
      if (item) {
        return this.sectionCrumbs(home, section.label, item);
      }
    }

    const otherItem = this.nav.otherItems.find((candidate) => candidate.path === url);
    if (otherItem) {
      if (otherItem.key === 'main') {
        return [{ label: home.label, path: home.path, current: true }];
      }
      return [
        { label: home.label, path: home.path },
        { label: otherItem.label, path: otherItem.path, current: true },
      ];
    }

    // Prefix match for parameterised detail routes (`.../sheets/:id/.` etc.).
    for (const section of this.nav.sections) {
      const item = section.items.find((candidate) => url.startsWith(candidate.path.slice(0, -1)));
      if (item) {
        return this.sectionCrumbs(home, section.label, item);
      }
    }

    return [{ label: home.label, path: home.path, current: true }];
  }

  private sectionCrumbs(
    home: { label: string; path: string },
    sectionLabel: string,
    item: { label: string; path: string },
  ): NavCrumb[] {
    return [
      { label: home.label, path: home.path },
      { label: sectionLabel },
      { label: item.label, path: item.path, current: true },
    ];
  }
}