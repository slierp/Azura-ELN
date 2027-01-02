import { Component } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { SessionService } from '../../core/session.service';
import { SPEC_IMPORTS } from '../../testing/spec-setup';

import { TimeFieldComponent } from './time-field.component';

const squeeze = (value: string): string => value.replace(/[\u00a0\u202f\u2009]/g, ' ');

/** Mirrors how the scheduling/resources screens bind the control. */
@Component({
    selector: 'app-spec-host',
    imports: [ReactiveFormsModule, TimeFieldComponent],
    template: `
    <form [formGroup]="form">
      <app-time-field
        formControlName="start"
        [step]="step"
        [ariaLabel]="label"
        min="00:00"
        [max]="max"
        required
        (change)="commits.push($event)"
      ></app-time-field>
    </form>`,
})
class SpecHostComponent {
  form = new FormGroup({ start: new FormControl<string>('') });
  commits: string[] = [];
  step = 1;
  max = '23:59';
  label = 'Start time';
}

describe('TimeFieldComponent', () => {
  let fixture: ComponentFixture<SpecHostComponent>;
  let host: SpecHostComponent;
  let session: SessionService;
  let input: HTMLInputElement;

  const getInput = (): HTMLInputElement =>
    fixture.nativeElement.querySelector('app-time-field input');

  /** What a user typing into the field produces. */
  const type = (value: string): void => {
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
  };
  const blur = (): void => { input.dispatchEvent(new Event('blur')); };

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SpecHostComponent, ...SPEC_IMPORTS],
    }).compileComponents();

    session = TestBed.inject(SessionService);
    session.locale.set('en-GB');

    fixture = TestBed.createComponent(SpecHostComponent);
    host = fixture.componentInstance;
    fixture.detectChanges();
    input = getInput();
  });

  it('renders the 24h format chosen in Global settings', () => {
    host.form.controls.start.setValue('14:30');
    fixture.detectChanges();
    expect(input.value).toBe('14:30');
  });

  it('switches to AM/PM when the session locale is en-US', () => {
    // The bug this widget fixes: the native control kept the browser's own
    // clock, so the setting had no visible effect on these forms.
    host.form.controls.start.setValue('14:30');
    session.locale.set('en-US');
    fixture.detectChanges();
    expect(squeeze(input.value)).toBe('02:30 PM');
  });

  it('commits the HH:mm model on blur, whichever format was typed', () => {
    type('9:05 pm');
    blur();
    expect(host.form.controls.start.value).toBe('21:05');
    expect(host.commits.at(-1)).toBe('21:05');
  });

  it('keeps the half-typed text until blur instead of committing 01:00', () => {
    host.form.controls.start.setValue('08:00');
    fixture.detectChanges();
    type('1');
    expect(host.form.controls.start.value).toBe('08:00');
    expect(host.commits.length).toBe(0);
    expect(input.value).toBe('1');
  });

  it('rejects an impossible time and restores the previous value', () => {
    host.form.controls.start.setValue('08:00');
    fixture.detectChanges();
    type('25:00');
    blur();
    fixture.detectChanges();
    expect(host.form.controls.start.value).toBe('08:00');
    expect(input.value).toBe('08:00');
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(input.classList).toContain('is-danger');
  });

  it('honours min/max like the native attributes did', () => {
    host.max = '09:00';
    host.form.controls.start.setValue('08:30');
    fixture.detectChanges();
    host.commits.length = 0;

    type('09:30');
    blur();
    fixture.detectChanges();

    expect(host.form.controls.start.value).toBe('08:30');
    expect(host.commits.length).toBe(0);
  });

  it('emits the empty string when cleared, so required still applies', () => {
    host.form.controls.start.setValue('08:00');
    fixture.detectChanges();
    type('');
    blur();
    expect(host.form.controls.start.value).toBe('');
    expect(host.form.controls.start.hasError('required')).toBeTrue();
    expect(host.commits.at(-1)).toBe('');
  });

  it('steps with the arrow keys and wraps within the bounds', () => {
    host.form.controls.start.setValue('14:30');
    fixture.detectChanges();
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
    expect(host.form.controls.start.value).toBe('14:31');

    host.step = 60;
    fixture.detectChanges();
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
    expect(host.form.controls.start.value).toBe('13:31');

    host.form.controls.start.setValue('23:59');
    fixture.detectChanges();
    host.step = 1;
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
    expect(host.form.controls.start.value).toBe('00:00');
  });

  it('disables the input when the form control is disabled', () => {
    host.form.controls.start.disable();
    fixture.detectChanges();
    expect(getInput().disabled).toBeTrue();
  });
});
