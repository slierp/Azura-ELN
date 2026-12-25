import { ChangeDetectionStrategy, Component, EventEmitter, HostListener, Input, Output, PLATFORM_ID, OnDestroy, inject, effect, input } from '@angular/core';
import { DestroyRef, DOCUMENT } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';
import { filter } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router, RouterLink, RouterLinkActive, NavigationStart } from '@angular/router';
import { CdkTrapFocus, FocusTrapFactory, InteractivityChecker } from '@angular/cdk/a11y';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { NavService } from '../../core/nav.service';
import { environment } from '../../app.environment';
import { buttonfields, extrafields, shellfields } from '../../app.enums';

/**
 * Mobile navigation drawer (prompt 06 D): the slide-in dialog opened by the
 * topbar hamburger. Renders the *same* `NavService` tree as the desktop
 * sidebar (prompt 04 — one model, two presentations) with ≥ 44 px touch
 * targets.
 *
 * Accessibility contract:
 * - `role="dialog"` + `aria-modal="true"`, labelled by `shellfields.navigation`;
 * - CDK focus trap (`cdkTrapFocus` + auto capture) — focus starts inside and
 *   is restored to the hamburger on close; `FocusTrapFactory`/`InteractivityChecker`
 *   are provided here because CDK 22 does not root-provide them;
 * - Escape and backdrop click close it; body scroll is locked while open;
 * - navigating (any router event) closes it;
 * - the slide-in animation only runs under `prefers-reduced-motion: no-preference`.
 *
 * Not rendered at all while closed, so desktop DOM keeps exactly one `<nav>`.
 */
@Component({
  selector: 'app-mobile-nav-drawer',
  imports: [RouterLink, RouterLinkActive, FontAwesomeModule, CdkTrapFocus],
  providers: [FocusTrapFactory, InteractivityChecker],
  templateUrl: './mobile-nav-drawer.component.html',
  styleUrl: './mobile-nav-drawer.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class MobileNavDrawerComponent implements OnDestroy {
  readonly nav = inject(NavService);
  private readonly platformId = inject(PLATFORM_ID);
  private readonly doc = inject(DOCUMENT);
  private readonly destroyRef = inject(DestroyRef);

  /**
   * Controlled by the shell; the drawer renders its panel only while true.
   * A signal input on purpose: the body-scroll-lock `effect()` below must
   * *track* it — a classic `@Input()` property write is invisible to effects.
   */
  readonly open = input<boolean>(false);
  @Output() readonly closed = new EventEmitter<void>();

  readonly version = environment.VERSION;
  readonly extrafields = extrafields;
  readonly shellfields = shellfields;
  readonly closeLabel = buttonfields.close;

  /** The messages entry from the same nav model ('other' bucket). */
  readonly messagesItem = this.nav.lookup('other', 'messages');

  /** Unread-message flag owned by the shell; passed through like the sidebar's. */
  @Input() newMessage = false;
  @Output() readonly newMessageClicked = new EventEmitter<void>();

  /** Restores the body scroll style when the drawer closes. */
  private previousOverflow: string | null = null;

  constructor(router: Router) {
    // Navigating anywhere closes the drawer (the menu did its job).
    router.events
      .pipe(filter((event) => event instanceof NavigationStart), takeUntilDestroyed(this.destroyRef))
      .subscribe(() => {
        if (this.open()) { this.closed.emit(); }
      });

    // Body scroll lock while open; browser-guarded (B1).
    effect(() => {
      if (!isPlatformBrowser(this.platformId)) { return; }
      const body = this.doc.body;
      if (!body) { return; }
      if (this.open() && this.previousOverflow === null) {
        this.previousOverflow = body.style.overflow;
        body.style.overflow = 'hidden';
      } else if (!this.open() && this.previousOverflow !== null) {
        body.style.overflow = this.previousOverflow;
        this.previousOverflow = null;
      }
    });
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    if (this.open()) { this.closed.emit(); }
  }

  ngOnDestroy(): void {
    // Safety net: never leave the body locked if the drawer is torn down open.
    if (this.previousOverflow !== null) {
      const body = this.doc.body;
      if (body) { body.style.overflow = this.previousOverflow; }
      this.previousOverflow = null;
    }
  }
}