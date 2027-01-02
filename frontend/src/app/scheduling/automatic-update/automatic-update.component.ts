import { inject, Component, OnInit, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { boolArrayToInt, intToBoolArray } from '../../core/date-utils';
import { SchedulingService } from '../scheduling.service';
import { FormBuilder, FormControl, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { Subscription } from 'rxjs';
import { RecurringAutomaticUpdate, AutomaticUpdate } from '../models/automatic-update.model'
import { navfields, apiresponses, buttonfields, privileges, days_s, days } from '../scheduling.enums'
import { tooltips, extrafields } from './automatic-update.enums'
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { RouterLink } from '@angular/router';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { NotificationService } from '../../core/notification.service';
import { describeApiError } from '../../shared/api-error';
import { DatetimeFieldComponent } from '../../ui/datetime-field/datetime-field.component';
import { TimeFieldComponent } from '../../ui/time-field/time-field.component';

@Component({
    selector: 'app-automatic-update',
    imports: [FontAwesomeModule, TooltipDirective, ReactiveFormsModule, RouterLink, PageShellComponent, DatetimeFieldComponent, TimeFieldComponent],
    templateUrl: './automatic-update.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './automatic-update.component.css'
})
export class AutomaticUpdateComponent implements OnInit, OnDestroy {
  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);
  // CRUD feedback comes from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  formRecurring: FormGroup | null = null;
  Model: RecurringAutomaticUpdate = new RecurringAutomaticUpdate();
  formUpdate: FormGroup | null = null;
  updateModel: AutomaticUpdate =  new AutomaticUpdate();
  // `saving`/`executing` drive button spinners only; CRUD feedback moved to
  // NotificationService (prompt 04, cluster C).
  saving: boolean = false;
  executing: boolean = false;

  durations: number[] = [...Array(14)].map((_, i) => 1 + i)
  day_names: string[] = Object.values(days_s).slice(0, 7);
  day_names_full: string[] = Object.values(days).slice(0, 7);  
  week_days_checkboxes: boolean[] = Array(7).fill(false)

  api_response: boolean = false;
  OnInitSubscription: Subscription = new Subscription();
  GMT_code_string: string = '';
  disabled: boolean = false;

  extrafields = extrafields;
  navfields = navfields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  tooltips = tooltips;
  privileges = privileges;

  page_section: string = 'schedules';
  page_component: string = 'updates';  
  page_privileges: number = 1;  

  constructor(
    private schedulingService: SchedulingService,
    private formBuilder: FormBuilder,
  ) {
  }

  ngOnInit(): void {
    this.session.refresh();
    if (!this.session.canEdit()) { this.disabled = true; }

    // get offset for globally set timezone
    const GMT_code = Intl.DateTimeFormat([], { timeZone: this.timezone, timeZoneName: 'shortOffset' }).formatToParts().find(o => o.type === 'timeZoneName')
    this.GMT_code_string = GMT_code?.value || '';
    this.buildForms();
    this.getSettings();
  }

  ngOnDestroy(): void {
    this.OnInitSubscription?.unsubscribe();  
  }

  buildForms() {

    this.formRecurring = this.formBuilder.group({
      update_time: [this.Model.update_time],
      week_days: [this.Model.week_days],
      clear_all: [this.Model.clear_all],
      clear_old: [this.Model.clear_old],
      enable: [this.Model.enable],
    })

    const localDate = new Date().toLocaleString('sv', { timeZone: this.timezone }).replace(' ', 'T');

    this.formUpdate = this.formBuilder.group({
      update_now: [this.updateModel.update_now],
      update_date: new FormControl({ value: localDate, disabled: true }),
      update_clear_all: [this.updateModel.clear_all],
    })

  }

  get updateNow() { return this.formUpdate?.get('update_now'); }
  get updateDate() { return this.formUpdate?.get('update_date'); }
  get recurringUpdateTime() { return this.formRecurring?.get('update_time'); }  
  get updateTime() { return this.formRecurring?.get('update_time'); }  

  getSettings() {

    if (this.disabled) {
      this.api_response = true;
      this.notify.fail(`${apiresponses.read_fail}: ${privileges.staff}`);
      return
    }

    this.OnInitSubscription = this.schedulingService.getRecurringUpdate().subscribe(

      {
        next: (res) => {
          this.api_response = true;
          if (res == null) {
            this.limitDateInput1hour();
            this.buildCheckboxes();
            return;
          }

          const update_time = this.schedulingService.convertFromUTCTime(res.update_time,this.timezone);

          this.formRecurring?.patchValue({
            update_time: update_time,
            week_days: res.week_days,
            clear_all: res.clear_all,
            clear_old: res.clear_old,
            enable: res.enable,
          });

          this.limitDateInput1hour();
          this.buildCheckboxes();
        },
        error: (err) => {
          this.api_response = true;
          this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        },
      }
    );
  }

  buildCheckboxes() {

    const boolArray = intToBoolArray(this.formRecurring?.controls['week_days'].value).reverse();

    for (let i = 0; i <= 6; i++) {
      if (boolArray[i]) { this.week_days_checkboxes[i] = true; }
    }

  }

  editSettings() {
    if(!this.formRecurring?.valid) { return; }

    this.saving = true;
    const formData = this.formRecurring?.getRawValue();
    const checkboxes = Object.assign([], this.week_days_checkboxes); // create clone so that reverse() does not change anything
    formData['week_days'] = boolArrayToInt(checkboxes.reverse());
    formData['update_time'] = this.schedulingService.convertToUTCTime(formData['update_time'], this.GMT_code_string)

    this.schedulingService.editRecurringUpdate(formData).subscribe(

      {
        complete: () => {
          this.notify.success(apiresponses.save_success);
          setTimeout(() => { this.saving = false; }, 3000);
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          setTimeout(() => { this.saving = false; }, 5000);
        },
      }

    );
  }

  automaticUpdate() {

    if(!this.formUpdate?.valid) { return; }

    this.executing = true;
    const form: any = this.formUpdate?.getRawValue();

    if (!this.updateNow?.value) {
      form['update_date'] = this.schedulingService.convertToUTCDateTime(form['update_date'], this.timezone)
    }
    else {
      delete form['update_date']
    }

    this.schedulingService.updateSchedule(form).subscribe(

      {
        complete: () => {
          this.notify.success(apiresponses.update_success);
          setTimeout(() => { this.executing = false; }, 3000);
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.update_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          setTimeout(() => { this.executing = false; }, 5000);
        },
      }

    );
  }

  stopSignal() {
    this.executing = true;

    this.schedulingService.stopSignalScheduling().subscribe(

      {
        complete: () => {
          this.notify.success(apiresponses.stop_success);
          setTimeout(() => { this.executing = false; }, 3000);
        },
        error: (err) => {
          // Stop failures historically surfaced under the update_fail label
          // (template gated on `update_fail || stop_fail`); keep that message.
          this.notify.fail(`${apiresponses.update_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          setTimeout(() => { this.executing = false; }, 5000);
        },
      }
    );
  }

  toggleProperty(formControlName: string) {
    const control = this.formUpdate?.get(formControlName);
    if (control) {
      control.setValue(!control.value);
      control.markAsTouched();
    }
  }
  
  togglePropertyRecurring(formControlName: string) {
    const control = this.formRecurring?.get(formControlName);
    if (control) {
      control.setValue(!control.value);
      control.markAsTouched();
    }
  }

  toggle_update_now() {
    this.toggleProperty('update_now');

    if (!this.updateNow?.value) {
      this.updateDate?.enable();
    }
    else {
      this.updateDate?.disable();
    }
  }

  toggle_update_clear_all() { this.toggleProperty('update_clear_all'); }
  toggle_enable() { this.toggleProperty('enable'); }   
  toggle_recurring_clear_all() { this.togglePropertyRecurring('clear_all'); } 

  limitDateInput1hour() {
    // Limit date and time changes to full hours
    let update_date = this.updateDate?.value;
    update_date = this.schedulingService.limitDateInput1hour(update_date);

    setTimeout(() => { // Do not immediately change values to avoid self-interference
      this.updateDate?.setValue(update_date);
    }, 1000);
  }

  limitTimeInput1hour() {
    let update_time = this.updateTime?.value;
    update_time = this.schedulingService.limitTimeInput1hour(update_time);

    setTimeout(() => { // Do not immediately change values to avoid self-interference
      this.updateTime?.setValue(update_time);
    }, 1000);
  }

}
