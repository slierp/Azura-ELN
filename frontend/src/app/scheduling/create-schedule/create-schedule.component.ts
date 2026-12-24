import { Component, OnInit, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { SchedulingService } from '../scheduling.service';
import { FormBuilder, FormControl, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { ScheduleCreation } from '../models/schedule-creation.model'
import { Subscription } from 'rxjs';
import { environment } from '../../app.environment';
import { CdkDragDrop, moveItemInArray, DragDropModule } from '@angular/cdk/drag-drop';
import { navfields, apiresponses, buttonfields, privileges, priorities, days, days_s } from '../scheduling.enums'
import { tooltips, extrafields } from './create-schedule.enums'
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { NgClass } from '@angular/common';
import { RouterLink } from '@angular/router';
import { PageHeaderComponent } from '../../shared/page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-create-schedule',
    imports: [DragDropModule, FontAwesomeModule, TooltipDirective, RouterLink, NgClass, ReactiveFormsModule, PageHeaderComponent, NotificationDirective],
    templateUrl: './create-schedule.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './create-schedule.component.css'
})
export class CreateScheduleComponent implements OnInit, OnDestroy {
  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';
  type: string = '';

  headers: any[] = [];
  selected_headers: any[] = [];
  createScheduleForm: FormGroup | null = null;
  creationModel: ScheduleCreation = new ScheduleCreation();
  read_success: boolean = true;
  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  error: string = '';
  create_fail: boolean = false;
  create_success: boolean = false;
  stop_fail: boolean = false;
  stop_success: boolean = false;
  executing: boolean = false;

  durations: number[] = [...Array(14)].map((_, i) => 1 + i)
  day_names: string[] = Object.values(days_s).slice(0, 7);
  day_names_full: string[] = Object.values(days).slice(0, 7);  
  week_days_checkboxes: boolean[] = Array(7).fill(false)

  OnInitSubscription: Subscription = new Subscription();
  disabled: boolean = false;
  order: number[] = [];
  api_response: boolean = false;

  extrafields = extrafields;
  navfields = navfields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  tooltips = tooltips;
  privileges = privileges;
  priorities = priorities;

  view_mode: boolean = true;

  page_section: string = 'schedules';
  page_component: string = 'create';
  page_privileges: number = 1;

  constructor(
    private schedulingService: SchedulingService,
    private formBuilder: FormBuilder,
    public library: FaIconLibrary,
  ) {
    library.addIconPacks(fas);     
  }

  ngOnInit(): void {
    this.getGlobals();
    this.getSettings();
  }

  ngOnDestroy(): void {
    this.OnInitSubscription?.unsubscribe();  
  }

  getGlobals() {
    [this.locale, this.timezone, this.type] = this.schedulingService.getGlobals();

    if (this.type != environment.COOKIE_VALUE_STAFF && this.type != environment.COOKIE_VALUE_ADMIN) {
      this.disabled = true;
    }

  }

  getSettings() {

    this.createScheduleForm = this.formBuilder.group({
      start_time: this.creationModel.start_time,
      end_time: this.creationModel.end_time,
      week_days: this.creationModel.week_days,
      schedule_duration: this.creationModel.schedule_duration,
      schedule_start_now: this.creationModel.schedule_start_now,
      schedule_start: new FormControl({ value: this.creationModel.schedule_start, disabled: this.creationModel.schedule_start_now }),
      strict_prioritization: this.creationModel.strict_prioritization,
      business_block: new FormControl({ value: this.creationModel.business_block, disabled: true }),      
      replace_existing: this.creationModel.replace_existing,
    })

    if (this.disabled) {
      this.error = privileges.staff;
      this.read_success = false;
      setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
      return
    }

    this.buildCheckboxes(); // load default values

    this.OnInitSubscription = this.schedulingService.getScheduleCreationSettings().subscribe(

      {
        next: (res: any) => {

          this.api_response = true;

          if (res == null) { this.buildCheckboxes(); return }

          this.headers = res.headers;

          // re-use active attribute to select/de-select headers
          this.headers.forEach((header: any) => header.active = false);

          const priority_list = res.priority_list;

          for (let id of priority_list) { // add previous priority items to priority list
            this.headers.forEach((element: any) => {
              if (element.id == id) { this.selected_headers.push(element); }
            });
          }

          if (!res.settings) { this.buildCheckboxes(); return; }

          const localDate = new Date().toLocaleString('sv', { timeZone: this.timezone }).replace(' ', 'T');
          let start_time = res.settings.start_time;
          let end_time = res.settings.end_time;
          let business_block = true;

          if (end_time === start_time) {
            start_time = end_time = '00:00';
            this.business_block?.setValue(false);
            this.business_block?.disable();      
            business_block = false;              
          }
          else {
            business_block = res.settings.business_block;
            this.business_block?.enable();            
          }

          this.createScheduleForm?.patchValue({
            start_time: start_time,
            end_time: end_time,
            week_days: res.settings.week_days,
            schedule_duration: res.settings.schedule_duration,
            schedule_start_now: true, // always override start now setting
            schedule_start: this.schedulingService.limitDateInput1hour(localDate),
            strict_prioritization: res.settings.strict_prioritization,
            business_block: business_block,
            replace_existing: res.settings.replace_existing,
          });

          this.limitDateInput1hour();
          this.buildCheckboxes();
        },
        error: (err) => {
          this.api_response = true;
          this.error = describeApiError(err, apiresponses.noresponse);
          this.read_success = false;
          setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
          const localDate = new Date().toLocaleString('sv', { timeZone: this.timezone }).replace(' ', 'T');
          this.createScheduleForm?.patchValue({ schedule_start: localDate });
          this.limitDateInput1hour();
          this.buildCheckboxes();
        },
      }

    );
  }

  editPriorityList() {

    if (!this.selected_headers.length) { return }

    this.saving = true;

    const selectedIds = this.selected_headers.map((header: any) => header.id);
    const formData = {'selected_ids': selectedIds };

    this.schedulingService.editSchedulePriorityList(formData).subscribe(

      {
        complete: () => {
          this.save_success = true;
          this.save_fail = false;
          setTimeout(() => { this.saving = false; this.save_success = false; }, 5000);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_success = false;
          this.save_fail = true;
          setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  createSchedule() {

    const week_days_int = this.schedulingService.boolArrayToInt([...this.week_days_checkboxes].reverse());  // create copy so that reverse() does not change anything

    if (!week_days_int) {
      this.error = extrafields.err_none;
      this.create_fail = true;
      setTimeout(() => { this.create_fail = false; this.error = ''; }, 3000);
      return
    }

    this.limitTimeInput(true);
    this.executing = true;

    let formData = this.createScheduleForm?.getRawValue();
    formData['week_days'] = week_days_int;

    if (!this.schedule_start_now?.value) {
      formData['schedule_start'] = this.schedulingService.convertToUTCDateTime(formData['schedule_start'], this.timezone);
    }
    else {
      delete formData['schedule_start']
    }

    this.schedulingService.createSchedule(formData).subscribe(

      {
        complete: () => {
          this.create_success = true;
          this.create_fail = false;
          setTimeout(() => { this.executing = false; this.create_success = false; }, 5000);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.create_success = false;
          this.create_fail = true;
          setTimeout(() => { this.executing = false; this.create_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  stopSignal() {
    this.executing = true;

    this.schedulingService.stopSignalScheduling().subscribe(
      {
        complete: () => {
          this.stop_success = true;
          this.stop_fail = false;
          setTimeout(() => { this.executing = false; this.stop_success = false; }, 5000);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.stop_success = false;
          this.stop_fail = true;
          setTimeout(() => { this.executing = false; this.stop_fail = false; this.error = ''; }, 5000);
        },
      }
    );
  }

  moveLeft(): void {
    this.selected_headers = this.selected_headers.filter((element: any) => !element.active);
    this.headers.forEach((element: any) => element.active = false)
  }

  moveAllLeft(): void {
    this.selected_headers = [];
    this.headers.forEach((element: any) => element.active = false);
  }

  moveRight(): void {
    for (let header of this.headers) {
      if (header.active) {
        header.active = false;
        if (!this.selected_headers.includes(header)) this.selected_headers.push(header);
      }
    }
  }

  moveAllRight(): void {
    this.headers.forEach((element: any) => {
      element.active = false;
      if (!this.selected_headers.includes(element)) this.selected_headers.push(element);
    });
  }

  buildCheckboxes() {
    this.week_days_checkboxes.fill(false);
    const boolArray = this.schedulingService.intToBoolArray(this.createScheduleForm?.controls['week_days'].value).reverse();
    for (let i = 0; i <= 6; i++) { if (boolArray[i]) { this.week_days_checkboxes[i] = true; } }
  }

  drop(event: CdkDragDrop<string[]>) {    
    moveItemInArray(this.selected_headers, event.previousIndex, event.currentIndex);
  }

  get start_time() { return this.createScheduleForm?.get('start_time'); }
  get end_time() { return this.createScheduleForm?.get('end_time'); }  
  get schedule_start_now() { return this.createScheduleForm?.get('schedule_start_now'); }
  get strict_prioritization() { return this.createScheduleForm?.get('strict_prioritization'); }
  get business_block() { return this.createScheduleForm?.get('business_block'); }
  get replace_existing() { return this.createScheduleForm?.get('replace_existing'); }
  get schedule_start() { return this.createScheduleForm?.get('schedule_start'); }

  toggleProperty(formControlName: string) {
    const control = this.createScheduleForm?.get(formControlName);
    if (control) {
      control.setValue(!control.value);
      control.markAsTouched();
    }
  }

  toggle_start_now() {
    this.toggleProperty('schedule_start_now');

    if (!this.schedule_start_now?.value) {
      this.schedule_start?.enable();
    }
    else {
      this.schedule_start?.disable();
    }

  }

  toggle_strict_prioritization() { this.toggleProperty('strict_prioritization'); }
  toggle_business_block() { this.toggleProperty('business_block');}
  toggle_replace_existing() { this.toggleProperty('replace_existing'); }

  limitTimeInput(fast: boolean = false) { // Limit time changes to 15 min

    let start_time = this.createScheduleForm?.controls['start_time'].value;
    let end_time = this.createScheduleForm?.controls['end_time'].value;
    [start_time, end_time] = this.schedulingService.limitTimeInputStartEnd(start_time, end_time);

    if (fast) {
      this.createScheduleForm?.controls['start_time'].setValue(start_time);
      this.createScheduleForm?.controls['end_time'].setValue(end_time);
    }

    setTimeout(() => { // Do not immediately change values to avoid self-interference
      this.createScheduleForm?.controls['start_time'].setValue(start_time);
      this.createScheduleForm?.controls['end_time'].setValue(end_time);
    }, 1000);

    if(start_time !== end_time) {
      this.business_block?.enable(); 
    }
    else {
      this.business_block?.setValue(false);
      this.business_block?.disable();
    }
  }

  limitDateInput1hour() {
    // Limit date and time changes to full hours
    let schedule_start = this.createScheduleForm?.controls['schedule_start'].value;
    schedule_start = this.schedulingService.limitDateInput1hour(schedule_start);

    setTimeout(() => { // Do not immediately change values to avoid self-interference
      this.createScheduleForm?.controls['schedule_start'].setValue(schedule_start);
    }, 1000);
  }

  convertAndFormatFromUTCDateTime(date: string) {
    return this.schedulingService.convertAndFormatFromUTCDateTime(date, this.locale, this.timezone);
  }
}
