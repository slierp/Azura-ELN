import { Component } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { SessionService } from '../../core/session.service';
import { registerSolidIconPacks, SPEC_IMPORTS } from '../../testing/spec-setup';

import { DatetimeFieldComponent } from './datetime-field.component';

const squeeze = (value: string): string => value.replace(/[\u00a0\u202f\u2009]/g, ' ');

/** Mirrors how Create schedule / Automatic update bind the control. */
@Component({
    selector: 'app-spec-host',
    imports: [ReactiveFormsModule, DatetimeFieldComponent],
    template: `
    <form [formGroup]="form">
      <app-datetime-field
        formControlName="when"
        [step]="step"
        ariaLabel="Start"
        required
        (change)="commits.push($event)"
      ></app-datetime-field>
    </form>`,
})
class SpecHostComponent {
  form = new FormGroup({ when: new FormControl<string>('') });
  commits: string[] = [];
  step = 1;
}

describe('DatetimeFieldComponent', () => {
  let fixture: ComponentFixture<SpecHostComponent>;
  let host: SpecHostComponent;
  let session: SessionService;
  let input: HTMLInputElement;

  const query = <T extends HTMLElement>(selector: string): T | null =>
    fixture.nativeElement.querySelector(selector);
  const all = (selector: string): HTMLElement[] =>
    Array.from(fixture.nativeElement.querySelectorAll(selector));

  /** What a user typing into the field produces. */
  const type = (value: string): void => {
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
  };
  const blur = (): void => { input.dispatchEvent(new Event('blur')); };
  const openPanel = (): void => {
    query<HTMLElement>('.az-dt-wrap')!.click();
    fixture.detectChanges();
  };
  const dayButton = (day: string): HTMLButtonElement =>
    all('.az-dt-cal-day').find((cell) => cell.textContent?.trim() === day) as HTMLButtonElement;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SpecHostComponent, ...SPEC_IMPORTS],
    }).compileComponents();
    await registerSolidIconPacks();

    session = TestBed.inject(SessionService);
    session.locale.set('en-GB');

    fixture = TestBed.createComponent(SpecHostComponent);
    host = fixture.componentInstance;
    fixture.detectChanges();
    input = query<HTMLInputElement>('app-datetime-field input')!;
  });

  it('renders the 24h format chosen in Global settings', () => {
    host.form.controls.when.setValue('2026-12-25T14:30:00');
    fixture.detectChanges();
    expect(input.value).toBe('25/12/2026 14:30');
  });

  it('switches to M/D/Y AM-PM when the session locale is en-US', () => {
    // The bug this widget fixes: the native control followed the browser
    // language, so the setting had no visible effect on these forms.
    host.form.controls.when.setValue('2026-12-25T14:30:00');
    session.locale.set('en-US');
    fixture.detectChanges();
    expect(squeeze(input.value)).toBe('12/25/2026 02:30 PM');
  });

  it('commits the datetime-local model on blur', () => {
    type('26/12/2026 08:00');
    blur();
    expect(host.form.controls.when.value).toBe('2026-12-26T08:00');
    expect(host.commits.at(-1)).toBe('2026-12-26T08:00');
  });

  it('accepts ISO regardless of the locale, so automation still fills it', () => {
    session.locale.set('en-US');
    fixture.detectChanges();
    type('2027-01-02T03:00:00');
    blur();
    expect(host.form.controls.when.value).toBe('2027-01-02T03:00');
  });

  it('keeps the clock when only the day is retyped', () => {
    host.form.controls.when.setValue('2026-12-25T14:30:00');
    fixture.detectChanges();
    type('05/01/2027');
    blur();
    expect(host.form.controls.when.value).toBe('2027-01-05T14:30');
  });

  it('rejects an unreadable value and restores the previous one', () => {
    host.form.controls.when.setValue('2026-12-25T14:30:00');
    fixture.detectChanges();
    type('not a date');
    blur();
    fixture.detectChanges();
    expect(host.form.controls.when.value).toBe('2026-12-25T14:30:00');
    expect(input.value).toBe('25/12/2026 14:30');
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(input.classList).toContain('is-danger');
  });

  it('emits the empty string when cleared, so required still applies', () => {
    host.form.controls.when.setValue('2026-12-25T14:30:00');
    fixture.detectChanges();
    type('');
    blur();
    expect(host.form.controls.when.value).toBe('');
    expect(host.form.controls.when.hasError('required')).toBeTrue();
  });

  it('opens the calendar and commits the picked day, keeping the clock', () => {
    host.form.controls.when.setValue('2026-12-25T14:30:00');
    fixture.detectChanges();

    openPanel();
    expect(query('.az-dt-cal')).toBeTruthy();
    expect(input.getAttribute('aria-expanded')).toBe('true');
    expect(query('.az-dt-cal-title')!.textContent).toBe('December 2026');
    // Monday-first for en-GB, unlike the en-US week the native picker used.
    expect(query('.az-dt-cal-weekday')!.textContent).toBe('Mon');

    dayButton('1').click();
    fixture.detectChanges();
    expect(host.form.controls.when.value).toBe('2026-12-01T14:30');
    expect(query('.az-dt-cal')).toBeNull();
  });

  it('navigates months with buttons named after their target month', () => {
    host.form.controls.when.setValue('2026-12-25T14:30:00');
    fixture.detectChanges();

    openPanel();
    const previous = query<HTMLElement>('.az-dt-cal-nav')!;
    expect(previous.getAttribute('aria-label')).toBe('November 2026');
    previous.click();
    fixture.detectChanges();
    expect(query('.az-dt-cal-title')!.textContent).toBe('November 2026');
  });

  it('dismisses the calendar on Escape and on an outside click', () => {
    openPanel();
    expect(query('.az-dt-cal')).toBeTruthy();

    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    fixture.detectChanges();
    expect(query('.az-dt-cal')).toBeNull();

    openPanel();
    expect(query('.az-dt-cal')).toBeTruthy();
    document.body.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    fixture.detectChanges();
    expect(query('.az-dt-cal')).toBeNull();
  });

  it('steps with the arrow keys, rolling over midnight', () => {
    host.form.controls.when.setValue('2026-12-25T14:30:00');
    fixture.detectChanges();
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
    expect(host.form.controls.when.value).toBe('2026-12-25T14:31');

    host.form.controls.when.setValue('2026-12-25T23:59:00');
    fixture.detectChanges();
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
    expect(host.form.controls.when.value).toBe('2026-12-26T00:00');
  });

  it('anchors the calendar to the viewport, so a scrolling modal cannot clip it', () => {
    openPanel();
    const panel = query<HTMLElement>('.az-dt-cal')!;
    expect(window.getComputedStyle(panel).position).toBe('fixed');
    // Positioned next to the field rather than at the sheet origin.
    expect(panel.style.top).toBeTruthy();
    expect(panel.style.left).toBeTruthy();
  });

  it('dismisses the calendar when the viewport scrolls or resizes', () => {
    openPanel();
    expect(query('.az-dt-cal')).toBeTruthy();

    document.dispatchEvent(new Event('scroll'));
    fixture.detectChanges();
    expect(query('.az-dt-cal')).toBeNull();

    openPanel();
    window.dispatchEvent(new Event('resize'));
    fixture.detectChanges();
    expect(query('.az-dt-cal')).toBeNull();
  });

  it('notices a scroll inside a scrolling container, which does not bubble', () => {
    // Bulma's .modal-card-body is the scroller in the booking and edit dialogs;
    // its scroll events stop at the element unless caught in the capture phase.
    const scroller = document.createElement('div');
    document.body.appendChild(scroller);
    try {
      openPanel();
      scroller.dispatchEvent(new Event('scroll'));
      fixture.detectChanges();
      expect(query('.az-dt-cal')).toBeNull();
    } finally {
      scroller.remove();
    }
  });

  it('attaches its listeners while open and drops them again on destroy', () => {
    const added = spyOn(document, 'addEventListener').and.callThrough();
    const removed = spyOn(document, 'removeEventListener').and.callThrough();

    openPanel();
    expect(added).toHaveBeenCalledWith('scroll', jasmine.any(Function), true);

    fixture.destroy();
    // Angular removes its own document listeners during teardown, so look for
    // this component's capture listener among them.
    const released = removed.calls.all().some((call) => call.args[0] === 'scroll' && call.args[2] === true);
    expect(released).toBeTrue();
  });

  it('disables the input and refuses to open when the control is disabled', () => {
    host.form.controls.when.disable();
    fixture.detectChanges();

    expect(query<HTMLInputElement>('app-datetime-field input')!.disabled).toBeTrue();
    query<HTMLElement>('.az-dt-wrap')!.click();
    fixture.detectChanges();
    expect(query('.az-dt-cal')).toBeNull();
  });
});

