import { Component, OnInit, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { Subscription } from 'rxjs';
import { SchedulingService } from '../scheduling.service';
import { FormBuilder, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { environment } from '../../app.environment';
import { navfields, apiresponses } from '../scheduling.enums'
import { tooltips, extrafields } from './eventlog.enums'
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { NgClass } from '@angular/common';
import { PageHeaderComponent } from '../../shared/page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-eventlog',
    imports: [FontAwesomeModule, TooltipDirective, NgClass, ReactiveFormsModule, PageHeaderComponent, NotificationDirective],
    templateUrl: './eventlog.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './eventlog.component.css'
})
export class EventlogComponent implements OnInit, OnDestroy {
  events: any[] = [];
  read_success: boolean = true;
  error: string = '';
  searchForm: FormGroup | null = null;
  processing_events: boolean = false;

  page_sizes: number[] = [10, 25, 50]
  num_pages: number = 1;
  page_delay: boolean = false;
  search_delay: boolean = false;

  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';

  api_response: boolean = false;
  OnInitSubscription: Subscription = new Subscription();
  request_page_number: number = 1;
  current_page_number: number = 1;
  page_nav_break: number = 5;
  page_nav_numbers: number[] = [];
  day_names: string[] = [];

  type: string = '';
  disabled: boolean = false;

  extrafields = extrafields;
  navfields = navfields;
  apiresponses = apiresponses;
  tooltips = tooltips;

  page_section: string = 'schedules';
  page_component: string = 'logbook';  
  page_privileges: number = 0;  

  constructor(
    private schedulingService: SchedulingService,
    private formBuilder: FormBuilder,
    public library: FaIconLibrary,
  ) { library.addIconPacks(fas); }

  ngOnInit(): void {
    this.getGlobals();
    this.buildForm();
    this.getEvents();
  }

  ngOnDestroy(): void {    
    this.OnInitSubscription?.unsubscribe();    
  }

  getGlobals() {
    [this.locale, this.timezone, this.type] = this.schedulingService.getGlobals();

    if (this.type != environment.COOKIE_VALUE_STAFF && this.type != environment.COOKIE_VALUE_ADMIN) {
      this.disabled = true;
    }

    var baseDate = new Date(Date.UTC(2017, 0, 2));

    for (let i = 0; i < 7; i++) {
      this.day_names.push(baseDate.toLocaleDateString(this.locale, { weekday: 'short' }));
      baseDate.setDate(baseDate.getDate() + 1);
    }
  }

  buildForm() {
    // create search form
    this.searchForm = this.formBuilder.group({
      page_number: 1,
      page_size: 10,
    })
  }

  getEvents() {
    if (this.search_delay) return;

    this.search_delay = true;
    setTimeout(() => { this.search_delay = false; }, 1000);

    const formData = this.searchForm?.getRawValue();

    this.processing_events = true;

    this.OnInitSubscription = this.schedulingService.getEventLogData(formData).subscribe(

      {
        next: (res) => {
          this.api_response = true;
          [this.events, this.num_pages] = Object.values(res); // cannot refer to properties by name for some reason

          for (const event of this.events) {
            event.runsheets = JSON.parse(event.runsheets);
          }

          if(this.request_page_number > this.num_pages) this.request_page_number = 1;
          this.current_page_number = this.request_page_number;

          if (this.current_page_number <= this.page_nav_break) {            
            const limit = Math.min(this.num_pages, this.page_nav_break);
            this.page_nav_numbers = Array.from({ length: limit }, (_, i) => i);
          }
          else {
            let limit = 1;

            if (this.current_page_number + limit >= this.num_pages) {
              limit = this.num_pages - this.current_page_number - 1;
            }

            this.page_nav_numbers = Array.from({ length: limit }, (_, i) => this.current_page_number + i - 2);            
          }
        },
        error: (err) => {
          this.api_response = true;
          this.error = describeApiError(err, apiresponses.noresponse);
          this.read_success = false;
          this.processing_events = false;
          setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
        },
        complete: () => {
          setTimeout(() => { this.processing_events = false; }, 3000);
        }
      }
    );
  }

  printTimeNeeded(duration: string) {
    if (duration == '00:00:00.000000' || duration == '00:00:00') { return "-" };

    const [hours, mins, secs] = duration.split(':').map(Number);
    if (!hours && !mins && !secs) return '&#8734;';

    let output = '';
    if (hours > 0) output += `${hours}h `;
    if (mins > 0) output += `${mins}m `;
    if (secs > 0) output += `${Math.round(secs * 100) / 100}s`;

    return output;
  }

  printBool(input: boolean) {
    return input ? extrafields.yes : extrafields.no;
  }

  printWeekdays(input: number) {
    if (input === 127) { return extrafields.all }
    if (input === 0) { return extrafields.none }

    const boolarray = this.schedulingService.intToBoolArray(input).reverse();
    const selectedDays = boolarray.map((day, index) => day ? this.day_names[index] : '').filter(day => day !== '');
    return selectedDays.length ? selectedDays.join(', ') : '';
  }

  prev_page() {
    if (this.page_delay || this.current_page_number <= 1) return;

    this.page_delay = true;
    setTimeout(() => { this.page_delay = false; }, 1000);

    this.searchForm?.controls['page_number'].setValue(--this.request_page_number);
    this.getEvents();
  }

  next_page() {
    if (this.page_delay || this.current_page_number >= this.num_pages) return;

    this.page_delay = true;
    setTimeout(() => { this.page_delay = false; }, 1000);

    this.searchForm?.controls['page_number'].setValue(++this.request_page_number);
    this.getEvents();
  }

  go_to_page(index: number) {
    if (this.page_delay || index === this.current_page_number) { return }

    this.page_delay = true;
    setTimeout(() => { this.page_delay = false; }, 1000);

    if (index > 0 && index <= this.num_pages) {
      this.searchForm?.controls['page_number'].setValue(this.request_page_number = index);
      this.getEvents();
    }
  }

  clearEvents() {

    this.processing_events = true;

    this.schedulingService.clearEventLogData().subscribe(

      {
        complete: () => {
          this.events = [];
          this.num_pages = 1;
          this.current_page_number = 1;
          this.request_page_number = 1;
          this.current_page_number = 1;
          this.page_nav_numbers = [];

          setTimeout(() => { this.processing_events = false; }, 3000);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.read_success = false;
          setTimeout(() => { this.read_success = true; this.error = ''; this.processing_events = false; }, 10000);
        },
      }

    );
  }

  printEmpty(input: string) {
    return input || '-';
  }

  convertAndFormatFromUTCDateTime(date: string) {
    return this.schedulingService.convertAndFormatFromUTCDateTime(date,this.locale,this.timezone)
  }

  formatTime(input: string) { // input includes seconds
    return this.schedulingService.formatTime(input, this.locale) 
  }

  printMessage(input: string) {
    return input === 'Started' ? extrafields.started : input;
  }

}
