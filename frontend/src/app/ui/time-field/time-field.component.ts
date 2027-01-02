import {
  ChangeDetectionStrategy, Component, ElementRef, EventEmitter, Input, Output,
  computed, forwardRef, inject, signal, viewChild,
} from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';
import { SessionService } from '../../core/session.service';
import { formatTimeMinutes, parseTimeText, timeMinutesToModel } from '../../core/locale-datetime';

/**
 * A time-of-day input that renders in the *session* locale, so the Global
 * settings "Date and time format" is actually honoured (`14:30` for `en-GB`,
 * `02:30 PM` for `en-US`).
 *
 * It replaces `<input type="time">`, whose rendering the page cannot influence
 * — see the header comment of `core/locale-datetime.ts`. The control value stays
 * the same `'HH:mm'` string the native control produced, so services, payloads
 * and `(change)` rounders (`limitTimeInput`, `limitTimeInput1hour`) are
 * untouched; the `change` output even fires at the same moments (blur and
 * arrow-key steps, not on every keystroke), because a half-typed `1` must not
 * be committed as `01:00`.
 */
@Component({
    selector: 'app-time-field',
    imports: [],
    providers: [
      { provide: NG_VALUE_ACCESSOR, useExisting: forwardRef(() => TimeFieldComponent), multi: true },
    ],
    template: `
    <input
      #field
      class="input az-tf-input"
      type="text"
      autocomplete="off"
      inputmode="text"
      [value]="display()"
      [placeholder]="placeholder()"
      [disabled]="isDisabled()"
      [attr.size]="size"
      [attr.aria-label]="ariaLabel || null"
      [attr.aria-invalid]="hasError() || null"
      [class.is-danger]="hasError()"
      (input)="onInput($any($event.target).value)"
      (blur)="commit()"
      (keydown.arrowup)="onStep($event, 1)"
      (keydown.arrowdown)="onStep($event, -1)"
    />`,
    styles: [`
    /* Bulma sizes .input at 100%; the native time control was intrinsically
       narrow (host CSS used to clamp it to 6-10em), so keep the field to its
       content width instead of stretching table cells and modal rows. */
    :host { display: inline-block; }
    input.az-tf-input { width: auto; }
    input.az-tf-input.is-danger { border-color: var(--az-danger); }
  `],
    changeDetection: ChangeDetectionStrategy.Eager,
})
export class TimeFieldComponent implements ControlValueAccessor {
  private readonly session = inject(SessionService);
  private readonly field = viewChild<ElementRef<HTMLInputElement>>('field');

  /** Override the session locale; leave unset to follow Global settings. */
  @Input() locale: string | null = null;
  /** Minutes added/subtracted by ArrowUp/ArrowDown (native parity: 1). */
  @Input() step = 1;
  /** Bounds as `'HH:mm'`, replacing the native `min`/`max` attributes. */
  @Input() min = '00:00';
  @Input() max = '23:59';
  /** Accessible name; hosts pass their already-localised field label. */
  @Input() ariaLabel = '';
  /** Intrinsic width in characters (fits `02:30 PM`). */
  @Input() size = 8;

  /** The committed value (`'HH:mm'`, or `''`) — like native `change`. */
  @Output() readonly change = new EventEmitter<string>();

  /** Minutes since midnight, or `null` when the field holds no time. */
  private readonly minutes = signal<number | null>(null);
  /** What the user has typed but not committed yet. */
  private readonly draft = signal<string | null>(null);
  protected readonly hasError = signal(false);
  protected readonly isDisabled = signal(false);

  private propagate: (value: string) => void = () => {};
  private touch: () => void = () => {};

  protected readonly activeLocale = computed(() => this.locale || this.session.locale());

  /** Placeholder doubles as the format hint: `00:00` vs `12:00 AM`. */
  protected readonly placeholder = computed(() => formatTimeMinutes(0, this.activeLocale()));

  protected readonly display = computed(() => {
    const typed = this.draft();
    if (typed !== null) { return typed; }
    const minutes = this.minutes();
    return minutes === null ? '' : formatTimeMinutes(minutes, this.activeLocale());
  });

  writeValue(value: string | null): void {
    this.draft.set(null);
    this.hasError.set(false);
    this.minutes.set(parseTimeText(value));
  }

  registerOnChange(fn: (value: string) => void): void { this.propagate = fn; }
  registerOnTouched(fn: () => void): void { this.touch = fn; }
  setDisabledState(isDisabled: boolean): void { this.isDisabled.set(isDisabled); }

  protected onInput(value: string): void { this.draft.set(value); }

  /** ArrowUp/ArrowDown step through the day, wrapping at the bounds. */
  protected onStep(event: Event, direction: 1 | -1): void {
    event.preventDefault();
    if (this.isDisabled()) { return; }

    const lower = this.bound(this.min, 0);
    const upper = this.bound(this.max, 24 * 60 - 1);
    const from = this.minutes() ?? parseTimeText(this.draft());
    let next = (from ?? 0) + direction * this.step;
    if (next > upper) { next = lower; }
    if (next < lower) { next = upper; }

    this.apply(next);
  }

  /** Commit on blur, exactly where the native control fired `change`. */
  protected commit(): void {
    this.touch();
    const typed = this.draft();
    if (typed === null) { return; }

    if (typed.trim() === '') {
      this.minutes.set(null);
      this.draft.set(null);
      this.hasError.set(false);
      this.propagate('');
      this.change.emit('');
      return;
    }

    const parsed = parseTimeText(typed);
    if (parsed === null || parsed < this.bound(this.min, 0) || parsed > this.bound(this.max, 24 * 60 - 1)) {
      // Reject it and let the previous value re-render: a half-typed time must
      // not silently rewrite the schedule.
      this.hasError.set(true);
      this.draft.set(null);
      this.syncInput();
      return;
    }

    this.draft.set(null);
    this.apply(parsed);
  }

  /**
   * Push the display back into the element. Angular's `[value]` binding only
   * writes when the bound string *changes*, so restoring a rejected value
   * after a keystroke would otherwise leave the bad text on screen.
   */
  private syncInput(): void {
    const input = this.field()?.nativeElement;
    if (input) { input.value = this.display(); }
  }

  private apply(minutes: number): void {
    this.minutes.set(minutes);
    this.hasError.set(false);
    const model = timeMinutesToModel(minutes);
    this.propagate(model);
    this.change.emit(model);
  }

  private bound(value: string, fallback: number): number {
    const parsed = parseTimeText(value);
    return parsed === null ? fallback : parsed;
  }
}

