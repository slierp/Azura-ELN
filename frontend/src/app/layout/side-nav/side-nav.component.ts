import { ChangeDetectionStrategy, Component, Input, Output, EventEmitter, computed, inject } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { NavService } from '../../core/nav.service';
import { NavStateService } from '../../core/nav-state.service';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { environment } from '../../app.environment';
import { extrafields, shellfields, tooltips } from '../../app.enums';

/**
 * Desktop sidebar (prompt 06 A/B): the single `NavService` tree — no second
 * copy of the menu — with per-section collapse and an icon-rail toggle
 * (260 px ↔ 68 px), both persisted through `NavStateService` (`nav_state`).
 *
 * - Active item: `routerLinkActive` pill with `aria-current="page"`.
 * - Collapsible section headers expose `aria-expanded`.
 * - Rail mode shows icons only, with the theme-safe tooltip per item.
 * - `<nav aria-label>` from the localized `shellfields.navigation`, logo at a
 *   sane ~40 px with a real `routerLink="/"`, version as muted micro-text.
 */
@Component({
  selector: 'app-side-nav',
  imports: [RouterLink, RouterLinkActive, FontAwesomeModule, TooltipDirective],
  templateUrl: './side-nav.component.html',
  styleUrl: './side-nav.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SideNavComponent {
  readonly nav = inject(NavService);
  readonly navState = inject(NavStateService);

  /** Unread-message flag owned by the shell (AppComponentCore polling). */
  @Input() newMessage = false;
  /** Emitted when the messages item is opened, so the shell can clear the flag. */
  @Output() readonly newMessageClicked = new EventEmitter<void>();

  readonly version = environment.VERSION;
  readonly extrafields = extrafields;
  readonly shellfields = shellfields;
  readonly tooltips = tooltips;

  /** The messages entry from the same nav model ('other' bucket). */
  readonly messagesItem = this.nav.lookup('other', 'messages');

  readonly railCollapsed = computed(() => this.navState.railCollapsed());
}