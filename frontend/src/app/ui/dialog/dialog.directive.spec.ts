import { Component, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';

import { AppDialogDirective } from './dialog.directive';

/**
 * Prompt 03 B16 follow-up — the dialog contract for the shared
 * `AppDialogDirective` on the hand-rolled Bulma modals:
 * role/aria while open, accessible naming, Escape (topmost dialog only),
 * focus capture/restore and the body scroll lock.
 */
@Component({
  selector: 'app-dialog-spec-host',
  imports: [AppDialogDirective],
  template: `
    <button id="opener" (click)="open.set(true)">open</button>

    @if (open()) {
      <div id="dialog" appDialog [appDialogLabel]="label()"
           (appDialogEscape)="escapeCount.update((c) => c + 1)">
        <h2 class="modal-card-title">Title</h2>
        <button id="inside">inside</button>
      </div>
    }

    <!-- The toggle family: the element always exists, only the flag flips —
         like the fullscreen grid overlays in the scheduling screens. -->
    <div id="toggled" [appDialog]="toggleOpen()"
         (appDialogEscape)="toggleEscapeCount.update((c) => c + 1)">
      <button id="inside-toggled">toggled inside</button>
    </div>
  `,
})
class DialogSpecHostComponent {
  readonly open = signal(false);
  readonly toggleOpen = signal(false);
  readonly label = signal<string | undefined>(undefined);
  readonly escapeCount = signal(0);
  readonly toggleEscapeCount = signal(0);
}

describe('AppDialogDirective', () => {
  let fixture: ComponentFixture<DialogSpecHostComponent>;
  let host: DialogSpecHostComponent;

  /** Flush the microtask that moves focus into the dialog. */
  async function settle(): Promise<void> {
    await new Promise<void>((resolve) => setTimeout(resolve));
    fixture.detectChanges();
  }

  function pressEscape(): void {
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  }

  function dialog(): HTMLElement | null {
    return fixture.nativeElement.querySelector('#dialog');
  }

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [DialogSpecHostComponent],
    }).compileComponents();

    fixture = TestBed.createComponent(DialogSpecHostComponent);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => {
    fixture.destroy();
    expect(document.body.style.overflow).toBe('');
  });

  it('renders no dialog semantics while closed', () => {
    const toggled = fixture.nativeElement.querySelector('#toggled') as HTMLElement;
    expect(toggled.getAttribute('role')).toBeNull();
    expect(toggled.getAttribute('aria-modal')).toBeNull();
  });

  it('applies the dialog contract while open and captures focus', async () => {
    (fixture.nativeElement.querySelector('#opener') as HTMLButtonElement).focus();
    host.open.set(true);
    fixture.detectChanges();
    await settle();

    const el = dialog()!;
    expect(el.getAttribute('role')).toBe('dialog');
    expect(el.getAttribute('aria-modal')).toBe('true');
    expect(el.getAttribute('tabindex')).toBe('-1');
    expect(document.body.style.overflow).toBe('hidden');
    // Focus moved to the first tabbable element inside the dialog.
    expect(document.activeElement!.id).toBe('inside');
  });

  it('names the dialog explicitly, or from a modal-card-title', async () => {
    host.label.set('Fullscreen grid');
    host.open.set(true);
    fixture.detectChanges();
    await settle();

    expect(dialog()!.getAttribute('aria-label')).toBe('Fullscreen grid');
  });

  it('labels the dialog from its modal-card-title when no label is given', async () => {
    host.open.set(true);
    fixture.detectChanges();
    await settle();

    const el = dialog()!;
    const titleId = el.getAttribute('aria-labelledby');
    expect(titleId).toBeTruthy();
    expect(el.querySelector(`#${titleId}`)?.textContent).toBe('Title');
  });

  it('closes only the topmost open dialog on Escape', async () => {
    host.open.set(true);
    fixture.detectChanges();
    await settle();

    host.toggleOpen.set(true); // stacked second → becomes topmost
    fixture.detectChanges();
    await settle();

    pressEscape();
    expect(host.toggleEscapeCount()).toBe(1);
    expect(host.escapeCount()).toBe(0);

    host.toggleOpen.set(false);
    fixture.detectChanges();
    await settle();

    pressEscape();
    expect(host.escapeCount()).toBe(1);
  });

  it('ignores Escape while closed', () => {
    pressEscape();
    expect(host.escapeCount()).toBe(0);
    expect(host.toggleEscapeCount()).toBe(0);
  });

  it('removes the contract and restores focus + scroll on close', async () => {
    const opener = fixture.nativeElement.querySelector('#opener') as HTMLButtonElement;
    opener.focus();
    host.open.set(true);
    fixture.detectChanges();
    await settle();
    expect(document.activeElement!.id).toBe('inside');

    host.open.set(false);
    fixture.detectChanges();
    await settle();

    expect(document.body.style.overflow).toBe('');
    expect(document.activeElement!.id).toBe('opener');
  });
});
