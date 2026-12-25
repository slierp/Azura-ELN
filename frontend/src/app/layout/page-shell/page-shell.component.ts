import { ChangeDetectionStrategy, Component, ContentChild, computed, inject, input } from '@angular/core';
import { TemplateRef } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { NavService } from '../../core/nav.service';
import { environment } from '../../app.environment';
import { privileges } from '../../app.enums';

/**
 * The standard page frame every screen wraps itself in (prompt 06 E).
 *
 * ```html
 * <app-page-shell section="resources" component="tools" [privilege]="1">
 *   <ng-template #actions> …toolbar buttons… </ng-template>
 *   …content…
 * </app-page-shell>
 * ```
 *
 * - Header band: icon + title resolved from the prompt-04 nav model
 *   (`NavService.lookup`), the privilege hint (prompt 03 B11 labels) and a
 *   right-aligned actions slot; replaces `app-page-header`'s hero band.
 *   `privilege` stays numeric (0/1/2) like the pages' existing
 *   `privileges_input` convention — no shared `Privilege` enum exists yet.
 * - Body: `--az-bg`, `calc(var(--az-space) * 1.5)` padding, capped by the
 *   app's `.window-max-width` measure, with a consistent vertical rhythm.
 * - The static-demo banner keeps `app-page-header`'s behaviour.
 *
 * Migration: `app-page-header` keeps working until a page is converted
 * (prompt 07); both may coexist during the migration.
 */
@Component({
  selector: 'app-page-shell',
  imports: [FontAwesomeModule, NgTemplateOutlet],
  templateUrl: './page-shell.component.html',
  styleUrl: './page-shell.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PageShellComponent {
  private readonly nav = inject(NavService);

  /** Nav section key, e.g. `'resources'`; `'other'` for shared pages. */
  readonly section = input<string>('');
  /** Nav item key within the section, e.g. `'tools'`. */
  readonly component = input<string>('');
  /** Privilege hint: 0 = none, 1 = staff, 2 = admin (page convention). */
  readonly privilege = input<number>(0);

  /** Optional right-aligned toolbar slot: `<ng-template #actions>`. */
  @ContentChild('actions', { static: false }) actionsTemplate?: TemplateRef<void>;

  /**
   * Optional heading/icon overrides for screens that are not a nav shortcut
   * of their own (prompt 07): the live timeline and a single experiment
   * sheet have no nav entry, so they pass an existing localised label /
   * icon instead of inventing new strings.
   */
  readonly titleOverride = input<string | null>(null);
  readonly iconOverride = input<string | null>(null);

  readonly staticEnvironment = environment.STATIC;
  readonly staticTitle = $localize`Demo version with static content`;

  readonly navItem = computed(() => this.nav.lookup(this.section(), this.component()));

  readonly title = computed(() => this.titleOverride() ?? this.navItem()?.label ?? '');
  readonly icon = computed(() => this.iconOverride() ?? this.navItem()?.icon ?? 'spinner');

  readonly privilegeHint = computed<string>(() => {
    switch (this.privilege()) {
      case 2: return privileges.admin;
      case 1: return privileges.staff;
      default: return '';
    }
  });
}