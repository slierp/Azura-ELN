import {
  ChangeDetectionStrategy, Component, ElementRef, EventEmitter, HostListener, Input, Output,
  computed, forwardRef, inject, signal, viewChild, type OnDestroy,
} from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { SessionService } from '../../core/session.service';
import {
  DateParts, DateTimeParts, buildDateTimeModel, dateDisplayPattern, dayLabel,
  firstDayOfWeekIndex, formatDateParts, formatTimeMinutes, monthGrid, monthLabel,
  parseDateTimeModel, parseDateTimeText, shiftDateTime, weekdayLabels,
} from '../../core/locale-datetime';

/** Today, in the same broken-down shape the calendar grid uses. */
function today(): DateParts {
  const now = new Date();
  return { year: now.getFullYear(), month: now.getMonth() + 1, day: now.getDate() };
}

/**
 * A date-and-time input that renders in the *session* locale: `25/12/2026
 * 14:30` under "24h D/M/Y" and `12/25/2026 02:30 PM` under "12h M/D/Y".
 *
 * It replaces `<input type="datetime-local">`, whose field order and clock the
 * page cannot influence (see `core/locale-datetime.ts`). Same contract as the
 * native control it replaces: the model is `'YYYY-MM-DDTHH:mm'`, `change` fires
 * on blur/step (so `formatDateTimeInput()` and `limitDateTimeInput()` keep
 * working), and typing is accepted in either the locale order or ISO.
 *
 * The calendar popover labels itself from `Intl` (month/weekday names), which
 * keeps it translated in all seven builds without adding translation units.
 */
@Component({
    selector: 'app-datetime-field',
    imports: [FontAwesomeModule],
    providers: [
      { provide: NG_VALUE_ACCESSOR, useExisting: forwardRef(() => DatetimeFieldComponent), multi: true },
    ],
    template: `
    <span class="az-dt-wrap" (click)="openPanel()">
      <input
        #field
        class="input az-dt-input"
        type="text"
        autocomplete="off"
        [value]="display()"
        [placeholder]="placeholder()"
        [disabled]="isDisabled()"
        [attr.size]="size"
        [attr.aria-label]="ariaLabel || null"
        [attr.aria-expanded]="open() && !isDisabled()"
        [attr.aria-invalid]="hasError() || null"
        [class.is-danger]="hasError()"
        (input)="onInput($any($event.target).value)"
        (blur)="commit()"
        (keydown)="onKeydown($event)"
      />
      <span class="icon is-small az-dt-icon" aria-hidden="true"><fa-icon icon="calendar"></fa-icon></span>
    </span>

    @if (open() && !isDisabled()) {
      <div class="az-dt-cal" role="dialog" [attr.aria-label]="monthTitle()"
           [style.top.px]="panelTop()" [style.left.px]="panelLeft()">
        <div class="az-dt-cal-head">
          <button type="button" class="az-dt-cal-nav" [attr.aria-label]="previousMonthLabel()" (click)="shiftMonth(-1, $event)">
            <fa-icon icon="chevron-left"></fa-icon>
          </button>
          <span class="az-dt-cal-title">{{ monthTitle() }}</span>
          <button type="button" class="az-dt-cal-nav" [attr.aria-label]="nextMonthLabel()" (click)="shiftMonth(1, $event)">
            <fa-icon icon="chevron-right"></fa-icon>
          </button>
        </div>
        <div class="az-dt-cal-grid az-dt-cal-weekdays">
          @for (label of weekdayHeader(); track $index) {
            <span class="az-dt-cal-weekday">{{ label }}</span>
          }
        </div>
        <div class="az-dt-cal-grid">
          @for (cell of days(); track $index) {
            @if (cell) {
              <button
                type="button"
                class="az-dt-cal-day"
                [class.az-dt-cal-selected]="isSelected(cell)"
                [class.az-dt-cal-today]="isToday(cell)"
                [attr.aria-current]="isToday(cell) ? 'date' : null"
                [attr.aria-label]="dayCellLabel(cell)"
                (click)="pickDay(cell, $event)"
              >{{ cell.day }}</button>
            } @else {
              <span class="az-dt-cal-day" aria-hidden="true"></span>
            }
          }
        </div>
      </div>
    }`,

    styles: [`
    /* Bulma stretches .input to 100%; the native datetime-local control kept to
       its content (host CSS used 16-20em), so the field stays intrinsic and
       leaves room for the decorative calendar glyph. */
    :host { display: inline-block; position: relative; }
    .az-dt-wrap { display: inline-flex; align-items: center; position: relative; }
    input.az-dt-input { width: auto; padding-right: 1.75rem; }
    input.az-dt-input.is-danger { border-color: var(--az-danger); }
    .az-dt-icon { position: absolute; right: 0.4rem; pointer-events: none; opacity: 0.6; }

    .az-dt-cal {
      /* Fixed, not absolute: the booking and edit dialogs are Bulma modals whose
         .modal-card-body scrolls (overflow: auto), which would clip - or stretch -
         a popover anchored to the field. place() anchors it to the viewport. */
      position: fixed; z-index: 30; width: 18rem;
      padding: 0.5rem; border: 1px solid var(--az-border); border-radius: 6px;
      background-color: var(--az-surface); color: var(--az-text); box-shadow: var(--az-shadow);
    }
    .az-dt-cal-head { display: flex; align-items: center; justify-content: space-between; gap: 0.25rem; }
    .az-dt-cal-title { flex: 1 1 auto; text-align: center; }
    .az-dt-cal-nav { border: 0; background: transparent; color: inherit; cursor: pointer; border-radius: 4px; padding: 0.15rem 0.4rem; }
    .az-dt-cal-nav:hover { background-color: color-mix(in srgb, var(--az-primary) 16%, transparent); }
    .az-dt-cal-grid { display: grid; grid-template-columns: repeat(7, 1fr); gap: 2px; margin-top: 0.25rem; text-align: center; }
    .az-dt-cal-weekday { font-size: 0.75rem; opacity: 0.7; }
    .az-dt-cal-day {
      border: 0; border-radius: 4px; background: transparent; color: inherit;
      cursor: pointer; font: inherit; padding: 0.15rem 0.25rem;
    }
    .az-dt-cal-day:hover { background-color: color-mix(in srgb, var(--az-primary) 16%, transparent); }
    .az-dt-cal-selected { background-color: var(--az-primary); color: var(--az-on-primary); }
    .az-dt-cal-today { box-shadow: inset 0 0 0 1px var(--az-border); }
  `],
    changeDetection: ChangeDetectionStrategy.Eager,
})
export class DatetimeFieldComponent implements ControlValueAccessor, OnDestroy {
  private readonly session = inject(SessionService);
  private readonly host = inject(ElementRef);
  private readonly field = viewChild<ElementRef<HTMLInputElement>>('field');

  /** Override the session locale; leave unset to follow Global settings. */
  @Input() locale: string | null = null;
  /** Minutes added/subtracted by ArrowUp/ArrowDown (native parity: 1). */
  @Input() step = 1;
  /** Accessible name; hosts pass their already-localised field label. */
  @Input() ariaLabel = '';
  /** Intrinsic width in characters (fits `12/25/2026 02:30 PM`). */
  @Input() size = 20;

  /** The committed value (`'YYYY-MM-DDTHH:mm'`, or `''`) — like native `change`. */
  @Output() readonly change = new EventEmitter<string>();

  private readonly value = signal<DateTimeParts | null>(null);
  private readonly draft = signal<string | null>(null);
  protected readonly hasError = signal(false);
  protected readonly isDisabled = signal(false);
  protected readonly open = signal(false);
  /** Month the popover shows; seeded from the value, else from today. */
  private readonly shownMonth = signal<DateParts>(today());
  /** Viewport coordinates of the popover, computed by place(). */
  protected readonly panelTop = signal(0);
  protected readonly panelLeft = signal(0);

  /** Popover size in px (18rem wide; head + weekday row + six weeks). */
  private static readonly PANEL_WIDTH = 18 * 16;
  private static readonly PANEL_HEIGHT = 21 * 16;

  private propagate: (value: string) => void = () => {};
  private touch: () => void = () => {};

  protected readonly activeLocale = computed(() => this.locale || this.session.locale());

  /** e.g. `dd/MM/yyyy 00:00` (`en-GB`) / `MM/dd/yyyy 12:00 AM` (`en-US`). */
  protected readonly placeholder = computed(
    () => `${dateDisplayPattern(this.activeLocale()).template} ${formatTimeMinutes(0, this.activeLocale())}`,
  );

  protected readonly display = computed(() => {
    const typed = this.draft();
    if (typed !== null) { return typed; }
    const value = this.value();
    if (!value) { return ''; }
    return `${formatDateParts(value.date, this.activeLocale())} ${formatTimeMinutes(value.minutes, this.activeLocale())}`;
  });

  protected readonly monthTitle = computed(() => {
    const month = this.shownMonth();
    return monthLabel(month.year, month.month, this.activeLocale());
  });

  protected readonly previousMonthLabel = computed(() => this.labelOfShift(-1));
  protected readonly nextMonthLabel = computed(() => this.labelOfShift(1));
  protected readonly weekdayHeader = computed(
    () => weekdayLabels(this.activeLocale(), firstDayOfWeekIndex(this.activeLocale())),
  );
  protected readonly days = computed(() => {
    const month = this.shownMonth();
    return monthGrid(month.year, month.month, firstDayOfWeekIndex(this.activeLocale()));
  });

  writeValue(model: string | null): void {
    const parsed = parseDateTimeModel(model);
    this.draft.set(null);
    this.hasError.set(false);
    this.value.set(parsed);
    if (parsed) { this.shownMonth.set({ year: parsed.date.year, month: parsed.date.month, day: 1 }); }
  }

  registerOnChange(fn: (value: string) => void): void { this.propagate = fn; }
  registerOnTouched(fn: () => void): void { this.touch = fn; }


  protected onInput(value: string): void { this.draft.set(value); }

  /** Commit on blur, exactly where the native control fired `change`. */
  protected commit(): void {
    this.touch();
    const typed = this.draft();
    if (typed === null) { return; }

    if (typed.trim() === '') {
      this.value.set(null);
      this.draft.set(null);
      this.hasError.set(false);
      this.propagate('');
      this.change.emit('');
      return;
    }

    // A date without a clock keeps the clock the field already had.
    const parsed = parseDateTimeText(typed, this.activeLocale(), this.value()?.minutes ?? 0);
    if (parsed === null) {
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

  protected onKeydown(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      if (this.open()) {
        this.setOpen(false);
        event.stopPropagation();
      }
      return;
    }

    // Alt+ArrowDown opens/closes the calendar, the Material convention.
    if (event.altKey && event.key === 'ArrowDown') {
      event.preventDefault();
      if (this.open()) {
        this.setOpen(false);
      } else {
        this.place();
        this.setOpen(true);
      }
      return;
    }

    if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      event.preventDefault();
      const value = this.value()
        ?? parseDateTimeText(this.draft() ?? '', this.activeLocale(), 0);
      if (!value) { return; }
      this.draft.set(null);
      this.apply(shiftDateTime(value, (event.key === 'ArrowUp' ? 1 : -1) * this.step));
    }
  }

  protected openPanel(): void {
    if (this.isDisabled()) { return; }
    const value = this.value();
    if (value) { this.shownMonth.set({ year: value.date.year, month: value.date.month, day: 1 }); }
    this.place();
    this.setOpen(true);
  }

  /**
   * Anchor the popover next to the field in *viewport* coordinates, flipping
   * above the input when the bottom of the screen is too close. Running only on
   * user interaction keeps `window` out of the prerender build.
   */
  private place(): void {
    const rect = this.field()?.nativeElement.getBoundingClientRect();
    if (!rect) { return; }
    const view = this.host.nativeElement.ownerDocument.defaultView ?? window;

    let left = rect.left;
    if (left + DatetimeFieldComponent.PANEL_WIDTH + 8 > view.innerWidth) {
      left = view.innerWidth - DatetimeFieldComponent.PANEL_WIDTH - 8;
    }
    let top = rect.bottom + 4;
    if (top + DatetimeFieldComponent.PANEL_HEIGHT + 8 > view.innerHeight) {
      const above = rect.top - DatetimeFieldComponent.PANEL_HEIGHT - 4;
      top = above > 8 ? above : Math.max(8, view.innerHeight - DatetimeFieldComponent.PANEL_HEIGHT - 8);
    }
    this.panelTop.set(Math.max(8, Math.round(top)));
    this.panelLeft.set(Math.max(8, Math.round(left)));
  }

  /**
   * Open or close the popover, keeping the viewport listeners attached only
   * while it is shown. They are added by hand because `@HostListener` has no
   * capture modifier, and the scroll that matters - the one inside a Bulma modal
   * body - neither bubbles nor reaches a plain window listener.
   */
  private setOpen(next: boolean): void {
    if (this.open() === next) { return; }
    this.open.set(next);
    const view = this.host.nativeElement.ownerDocument.defaultView;
    if (!view) { return; }
    if (next) {
      view.document.addEventListener('scroll', this.dismiss, true);
      view.addEventListener('resize', this.dismiss);
    } else {
      view.document.removeEventListener('scroll', this.dismiss, true);
      view.removeEventListener('resize', this.dismiss);
    }
  }

  /** A fixed popover must not drift away from the field it belongs to. */
  private readonly dismiss = (): void => {
    if (this.open()) { this.setOpen(false); }
  };

  /** Clicking anywhere else dismisses the popover, like the native picker. */
  @HostListener('document:click', ['$event'])
  protected onDocumentClick(event: MouseEvent): void {
    if (!this.open()) { return; }
    if (this.host.nativeElement.contains(event.target as Node)) { return; }
    this.setOpen(false);
  }

  protected isSelected(cell: DateParts): boolean {
    const value = this.value();
    return !!value && value.date.year === cell.year && value.date.month === cell.month && value.date.day === cell.day;
  }

  protected isToday(cell: DateParts): boolean {
    const now = today();
    return now.year === cell.year && now.month === cell.month && now.day === cell.day;
  }

  protected dayCellLabel(cell: DateParts): string { return dayLabel(cell, this.activeLocale()); }

  protected shiftMonth(delta: number, event?: MouseEvent): void {
    event?.stopPropagation();
    const month = this.shownMonth();
    const shifted = new Date(month.year, month.month - 1 + delta, 1);
    this.shownMonth.set({ year: shifted.getFullYear(), month: shifted.getMonth() + 1, day: 1 });
  }

  protected pickDay(cell: DateParts, event?: MouseEvent): void {
    event?.stopPropagation();
    const value = this.value();
    this.draft.set(null);
    this.apply({ date: cell, minutes: value?.minutes ?? 0 });
    this.setOpen(false);
    this.field()?.nativeElement.focus();
  }

  private apply(value: DateTimeParts): void {
    this.value.set(value);
    this.hasError.set(false);
    const model = buildDateTimeModel(value);
    this.propagate(model);
    this.change.emit(model);
  }

  /** Accessible name of a month-step button, e.g. `November 2026`. */
  private labelOfShift(delta: number): string {
    const month = this.shownMonth();
    const shifted = new Date(month.year, month.month - 1 + delta, 1);
    return monthLabel(shifted.getFullYear(), shifted.getMonth() + 1, this.activeLocale());
  }

  setDisabledState(isDisabled: boolean): void {
    this.isDisabled.set(isDisabled);
    if (isDisabled) { this.setOpen(false); }
  }

  ngOnDestroy(): void {
    this.setOpen(false);
  }
}

