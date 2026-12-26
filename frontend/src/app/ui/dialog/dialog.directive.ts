import {
  Directive,
  ElementRef,
  EventEmitter,
  HostListener,
  OnDestroy,
  Output,
  PLATFORM_ID,
  booleanAttribute,
  effect,
  inject,
  input,
} from '@angular/core';
import { DOCUMENT, isPlatformBrowser } from '@angular/common';
import { FocusTrap, FocusTrapFactory, InteractivityChecker } from '@angular/cdk/a11y';

/**
 * Dialog accessibility contract for the hand-rolled Bulma modals (prompt 03
 * B16, shipped in the post-release follow-up):
 *
 * - `role="dialog"` + `aria-modal="true"` while open;
 * - named by `[appDialogLabel]`, else by the first `.modal-card-title` / `<p>`
 *   inside the dialog (auto `aria-labelledby`);
 * - Escape closes it — but only the *topmost* open dialog, so an editor
 *   stacked over a fullscreen grid closes one layer at a time;
 * - CDK focus trap: focus moves into the dialog when it opens (first tabbable,
 *   else the dialog itself) and returns to the opener when it closes;
 * - body scroll is locked while open.
 *
 * Two usage shapes, matching the two modal families in this app:
 *
 * 1. `@if`-wrapped dialogs (the directive exists only while open):
 *    `<div class="modal is-active" appDialog (appDialogEscape)="cancelConfirm()">`
 * 2. class-toggled overlays (the element always exists):
 *    `<div [ngClass]="modal_active ? 'modal is-active' : ''" [appDialog]="modal_active"
 *          (appDialogEscape)="modal_mode_off()">`
 *
 * SSR-safe: focus/scroll work is browser-guarded (prompt 03 B1); the
 * prerendered markup is unchanged because a closed dialog sets no attributes.
 */

/** Open dialogs in activation order; Escape only reaches the last one. */
const OPEN_DIALOGS: AppDialogDirective[] = [];
let nextLabelId = 0;

@Directive({
  selector: '[appDialog]',
  // CDK 22 does not root-provide these; the mobile drawer (prompt 06) uses the
  // same component-level providers pattern for its focus trap.
  providers: [FocusTrapFactory, InteractivityChecker],
})
export class AppDialogDirective implements OnDestroy {
  private readonly element = inject(ElementRef<HTMLElement>);
  private readonly doc = inject(DOCUMENT);
  private readonly platformId = inject(PLATFORM_ID);
  private readonly focusTrapFactory = inject(FocusTrapFactory);

  /** Whether the dialog is currently shown. A bare `appDialog` (the `@if`
   *  family) is always open while it exists; toggle overlays bind a boolean. */
  readonly open = input(true, { alias: 'appDialog', transform: booleanAttribute });

  /** Explicit accessible name; when omitted the directive labels the dialog
   *  from the first `.modal-card-title` / `<p>` inside it. */
  readonly dialogLabel = input<string | undefined>(undefined, { alias: 'appDialogLabel' });

  /** Emitted on Escape while this dialog is the topmost open one. */
  @Output() readonly appDialogEscape = new EventEmitter<void>();

  private active = false;
  private destroyed = false;
  private trap: FocusTrap | null = null;
  private previouslyFocused: HTMLElement | null = null;
  private previousOverflow: string | null = null;

  constructor() {
    effect(() => {
      if (this.open()) {
        this.activate();
      } else {
        this.deactivate();
      }
    });
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    if (!this.active) return;
    // Only the dialog on top of the stack closes — layered modals unwind one
    // level per Escape, never both at once.
    if (OPEN_DIALOGS[OPEN_DIALOGS.length - 1] !== this) return;
    this.appDialogEscape.emit();
  }

  ngOnDestroy(): void {
    this.destroyed = true;
    this.deactivate();
  }

  private activate(): void {
    if (this.active) return;
    this.active = true;
    OPEN_DIALOGS.push(this);

    const el = this.element.nativeElement;
    el.setAttribute('role', 'dialog');
    el.setAttribute('aria-modal', 'true');
    // Focus target when the content holds nothing tabbable.
    el.setAttribute('tabindex', '-1');
    this.applyAccessibleName(el);

    if (!isPlatformBrowser(this.platformId)) return;

    const active = this.doc.activeElement;
    this.previouslyFocused =
      active instanceof HTMLElement && !el.contains(active) ? active : null;

    const body = this.doc.body;
    if (body) {
      this.previousOverflow = body.style.overflow;
      body.style.overflow = 'hidden';
    }

    this.trap = this.focusTrapFactory.create(el);

    // Let the current render pass finish (toggle overlays gain their Bulma
    // `modal is-active` classes in the same cycle) before stealing focus.
    Promise.resolve().then(() => {
      if (this.destroyed || !this.active) return;
      this.trap
        ?.focusInitialElementWhenReady()
        .then((focused) => {
          if (!focused && this.active && !this.destroyed) {
            el.focus();
          }
        })
        .catch(() => {
          /* the dialog vanished mid-focus — nothing to restore to */
        });
    });
  }

  private deactivate(): void {
    if (!this.active) return;
    this.active = false;
    const index = OPEN_DIALOGS.indexOf(this);
    if (index >= 0) OPEN_DIALOGS.splice(index, 1);

    const el = this.element.nativeElement;
    el.removeAttribute('role');
    el.removeAttribute('aria-modal');
    el.removeAttribute('tabindex');
    el.removeAttribute('aria-label');
    el.removeAttribute('aria-labelledby');

    this.trap?.destroy();
    this.trap = null;

    if (this.previousOverflow !== null) {
      const body = this.doc.body;
      if (body) body.style.overflow = this.previousOverflow;
      this.previousOverflow = null;
    }

    const target = this.previouslyFocused;
    this.previouslyFocused = null;
    if (target && target.isConnected) target.focus();
  }

  private applyAccessibleName(el: HTMLElement): void {
    const explicit = this.dialogLabel();
    if (explicit) {
      el.setAttribute('aria-label', explicit);
      return;
    }
    const title =
      el.querySelector<HTMLElement>('.modal-card-title') ??
      el.querySelector<HTMLElement>('p');
    if (title) {
      if (!title.id) title.id = `app-dialog-label-${nextLabelId++}`;
      el.setAttribute('aria-labelledby', title.id);
    }
  }
}
