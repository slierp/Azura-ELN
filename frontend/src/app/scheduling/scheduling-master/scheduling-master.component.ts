import { Component, OnInit, OnDestroy, NgZone, inject, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { intToBoolArray } from '../../core/date-utils';
import { Location } from '@angular/common';
import { SchedulingService } from '../scheduling.service';
import { Subscription } from 'rxjs';
import { ScheduleCreation } from '../models/schedule-creation.model';
import { Item, RowElement } from '../models/gantt-chart.model';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Title } from '@angular/platform-browser';
import { navfields, apiresponses, buttonfields } from '../scheduling.enums'
import { tooltips, extrafields } from './scheduling-master.enums'
import { TooltipDirective } from '../../ui/tooltip.directive';
import { NgClass } from '@angular/common';
import { ViewScheduleComponent } from '../view-schedule/view-schedule.component';
import { MakeBookingComponent } from '../make-booking/make-booking.component';
import { EditScheduleComponent } from '../edit-schedule/edit-schedule.component';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import dayjs from 'dayjs';
import type { Dayjs } from 'dayjs';
import { NotificationService } from '../../core/notification.service';
import { RefreshGuardService } from '../../core/refresh-guard.service';
import { describeApiError } from '../../shared/api-error';

/**
 * 15-minute slots covering the half-open range [start, end) plus the closing
 * boundary slot (prompt 03 B13, DST-aware): `diff('minutes')` measures real
 * elapsed time, so a daylight-saving day (23 or 25 hours) yields 4 fewer or
 * more slots than a 24-hour day instead of silently misaligning the blocking
 * grid with the gantt's real-minute width.
 */
export function slotCount(start: Dayjs, end: Dayjs): number {
  return 1 + Math.max(0, Math.round(end.diff(start, 'minutes') / 15));
}

@Component({
    selector: 'app-scheduling-master',
    imports: [TooltipDirective, NgClass, FontAwesomeModule, RouterLink, ViewScheduleComponent, MakeBookingComponent, EditScheduleComponent, PageShellComponent],
    providers: [RefreshGuardService],
    templateUrl: './scheduling-master.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './scheduling-master.component.css'
})
export class SchedulingMasterComponent implements OnInit, OnDestroy {

  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);
  // CRUD feedback + refresh cooldown come from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);
  public readonly refreshGuard = inject(RefreshGuardService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }
  datetime = '1990-01-01T00:00:00';

  disabled: boolean = false;
  view_mode: number = 0;
  sort_mode: number = 0; // 0 is sort by resources; 1 is sort by experiments

  subscription: Subscription = new Subscription();

  items: Item[] = [];
  _items: Item[] = []; // for receiving django items before further processing to items
  row_elements: RowElement[] = [];
  tools: RowElement[] = [];
  operators: RowElement[] = [];
  areas: string[] = [];

  start: any = dayjs().startOf('day');
  end: any = dayjs().endOf('day');
  currentTime: any; // dayjs object implicitly has any type

  creation_settings = new ScheduleCreation;
  last_update: string = '01/01/90, 00:00';
  api_response: boolean = false;
  stop_refresh_loop: boolean = false;
  id: string | null = '';
  title_prefix: string = '';
  // Tracked so ngOnDestroy can stop the refresh loop (prompt 03 B3).
  private refreshInterval?: ReturnType<typeof setInterval>;

  tooltips = tooltips;
  navfields = navfields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  extrafields = extrafields;

  constructor(
    public route: ActivatedRoute,
    public router: Router,
    public schedulingService: SchedulingService,
    public private_location: Location,
    public titleService: Title,
  ) {

    // run loop outside angular to enable timely build process
    const ngZone = inject(NgZone);
    ngZone.runOutsideAngular(() => {
      this.refreshInterval = setInterval(() => this.refresh_loop(), 10 * 60 * 1000);
    });    
  }

  ngOnInit(): void {
    this.handleNavigation();
    this.refreshGuard.lock(); // disable clicking refresh right away
    this.session.refresh();
    if (!this.session.canEdit()) { this.disabled = true; }
    this.getScheduleData();    
  }

  handleNavigation() {
    this.title_prefix = this.titleService.getTitle();
    const id = this.route.snapshot.paramMap.get('id');
    if(id) {
      this.id = id;
      this.toggleTab(this.id);
    }
  }

  ngOnDestroy(): void {
    this.subscription?.unsubscribe();
    this.stop_refresh_loop = true; // disable automatic refresh
    if (this.refreshInterval !== undefined) {
      clearInterval(this.refreshInterval); // prompt 03 B3: stop the loop on destroy
    }
  }

  getScheduleData() {
    this.subscription = this.schedulingService.getScheduleData().subscribe(

      {
        next: (res: any) => {

          if (res == null) { return }

          this.initializeScheduleData(res)

          // unlimited resource for wait steps
          const wait_element = new RowElement();
          wait_element.name = navfields.wait_s;
          wait_element.object_type = 2 // change later
          wait_element.object_id = 0;
          wait_element.availability_set = false;
          wait_element.title = navfields.wait;

          // items
          const _items: Item[] = res.items;

          // chart will give error if there are no row_elements, so discontinue
          if (!this.tools.length && !this.operators.length) return;

          // add tools and operators
          this.row_elements = [...this.tools, ...this.operators, wait_element];

          // re-number elements consecutively
          this.row_elements.forEach((element: any, index: number) => { element.id = index });

          this.createBlockingItems();

          // process django items and assign them to rows
          _items.forEach((_item: any) => {
            let newItem: Item = {
              id: _item.id,
              user_id: _item.user_id,
              header_id: _item.header_id,
              code: _item.code,
              prefix: _item.prefix,
              user_booking: _item.user_booking,
              previous_id: _item.previous_id,
              name: _item.name,
              object_id: _item.object_id,
              object_type: _item.object_type,
              start: dayjs(new Date(_item.start + 'Z').toLocaleString('en-US', { timeZone: this.timezone })),
              end: dayjs(new Date(_item.stop + 'Z').toLocaleString('en-US', { timeZone: this.timezone })),
              row_id: -1, // do not display by default
              blocked: false,
              resource_name: '',
              area: '',
            };

            // find row_id; items with no resource (object_id=0) will not be added
            this.row_elements.forEach((element, element_index) => {
              if (element.object_id == newItem.object_id && element.object_type == newItem.object_type) {
                newItem.row_id = element_index;
              }
            });

            // add wait steps to last row element
            if (newItem.object_type == 2) { newItem.row_id = this.row_elements.length - 1 }

            this.items.push(newItem);
          });

          this.schedulingService.itemsChange(this.items);         
          this.api_response = true;
        },
        error: (err) => {
          this.api_response = true;
          this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        },
      }
    );
  }

  initializeScheduleData(res: any) {
    // reset data
    [this.items, this.tools, this.operators, this.row_elements] = [[], [], [], []];

    // time
    this.datetime = new Date(res.time + 'Z').toLocaleString('en-US', { timeZone: this.timezone })

    // gives correct time but dayjs still thinks it is in timezone that the browser is indicating
    // completely unable to change timezone in dayjs so ignore timezone in dayjs!
    this.currentTime = dayjs(this.datetime)

    // settings
    const settings = res.settings;
    Object.assign(this.creation_settings, settings);

    // list all areas
    let areas: string[] = []

    for (const tool of res.tools) {
      const element = new RowElement();
      Object.assign(element, { 
        ...tool,
        object_id: tool.id,
        object_type: 0,
        title: tool.specification || ''
      });
      if (tool.area.length) areas.push(tool.area);
      this.tools.push(element);
    }

    for (const operator of res.operators) {
      const element = new RowElement();
      Object.assign(element, { 
        ...operator,
        object_id: operator.id,
        object_type: 1,
        title: operator.specification || ''
      });
      if (operator.area.length) areas.push(operator.area);
      this.operators.push(element);
    }

    // create unique set of areas
    this.areas = [...new Set(areas), buttonfields.selectall];
  }

  createBlockingItems() {
    // convert week_days to booleans
    let boolarray = intToBoolArray(this.creation_settings.week_days).reverse()
    while (boolarray.length < 7) boolarray.push(false);

    const rangeStart = this.currentTime.startOf('day');
    // Prompt 03 B13 (DST): the slot grid spans the *actual* minutes between
    // the range start and start + schedule_duration days. A daylight-saving
    // day has 23 or 25 hours, so the grid grows/shrinks by 4 slots and stays
    // aligned with the gantt's real-time axis (this replaces the old fixed
    // `schedule_duration * 24 * 4` wall-clock count).
    const rangeEnd = rangeStart.add(this.creation_settings.schedule_duration, 'days');
    const intervals = slotCount(rangeStart, rangeEnd);

    let creationSettingsBlock: boolean[] = [];
    let intervalStart = rangeStart;

    const start_time = dayjs(`2010-01-01 ` + this.creation_settings.start_time);
    const end_time = dayjs(`2010-01-01 ` + this.creation_settings.end_time);

    if (start_time.isAfter(end_time)) return;

    // create blocking based on schedule creation settings
    for (let i = 0; i < intervals; i++) {
      let blocked = false;
      const dayNumber = intervalStart.day() === 0 ? 6 : intervalStart.day() - 1;

      if (!boolarray[dayNumber]) blocked = true;
      else if ((this.creation_settings.start_time !== this.creation_settings.end_time) && this.creation_settings.business_block) {
        const time = dayjs(`2010-01-01 ` + intervalStart.hour() + ':' + intervalStart.minute());
        if (start_time > time || end_time <= time) blocked = true;
      }

      creationSettingsBlock.push(blocked)
      intervalStart = intervalStart.add(15, 'minutes');
    }

    // create blocking based on individual resource availability
    this.row_elements.forEach((element: any) => {
      element.load = [...creationSettingsBlock]; // clone array

      if (element.availability_set) {
        // Rewind the slot cursor to the range start for every resource: the
        // settings loop above consumed it through the whole range, so the
        // availability of every resource after the first used to be evaluated
        // at shifted (wrong) times.
        intervalStart = rangeStart;
        let boolarray = intToBoolArray(element.week_days).reverse()
        while (boolarray.length < 7) boolarray.push(false);

        const start_time = dayjs(`2010-01-01 ` + element.start_time);
        const end_time = dayjs(`2010-01-01 ` + element.end_time);

        for (let i = 0; i < element.load.length; i++) {
          let blocked = false;
          const dayNumber = intervalStart.day() === 0 ? 6 : intervalStart.day() - 1;

          if (!boolarray[dayNumber]) blocked = true;
          else if (element.start_time !== element.end_time) {
            const time = dayjs(`2010-01-01 ` + intervalStart.hour() + ':' + intervalStart.minute());
            if (start_time > time || end_time <= time) blocked = true;
          }

          if (blocked) element.load[i] = true;
          intervalStart = intervalStart.add(15, 'minutes');
        }
      }
    });

    // create schedule items for blocked hours
    this.row_elements.forEach((element: any) => {
      let createItemStart = this.currentTime.startOf('day');
      let item_start = this.currentTime.startOf('day');
      let needNewItem = false;

      for (let i = 0; i < element.load.length; i++) {
        if (!needNewItem && element.load[i]) {
          item_start = createItemStart;
          needNewItem = true;
        }

        const lastInterval = i === element.load.length - 1

        if (needNewItem && (!element.load[i] || lastInterval)) {
          let item = new Item;
          item.blocked = true;
          item.id = 0;
          item.code = 0;
          item.user_id = 0;
          item.user_booking = false;
          item.header_id = 0;
          item.prefix = '';
          item.name = '';
          item.previous_id = 0;
          item.start = item_start;
          item.end = createItemStart;
          item.row_id = element.id;

          this.items.push(item)
          needNewItem = false;
        }

        createItemStart = createItemStart.add(15, 'minutes');
      }
    });
  }

  refresh() {
    this.refreshGuard.lock();

    this.api_response = false;
    this.getScheduleData();
  }

  refresh_loop() { // refresh schedule every few minutes if in viewing mode
    if (this.stop_refresh_loop) return;
    if (this.view_mode == 0 && this.refreshGuard.cooledDown()) this.refresh();
  }

  toggleTab(mode: string | null) {
    const sortTitle = this.sort_mode === 1 ? 'timeline' : 'schedule';

    switch (mode) {
      case 'view': {
        this.switchViewMode(sortTitle,'view');    
        break;
      }
      case 'add': {
        this.switchViewMode(sortTitle,'add');          
        break;
      }
      case 'edit': {
        this.switchViewMode(sortTitle,'edit');
        break;
      }
      case 'sort_by_resources': {
        this.switchSortMode('schedule');
        break;
      }
      case 'sort_by_runsheets': {
        this.switchSortMode('timeline');  
        break;
      }      
      default: {            
        this.private_location.replaceState('/schedules/schedule/view/');
        this.view_mode = 0; 
        this.sort_mode = 0;
        this.titleService.setTitle(this.title_prefix + ' - ' + 'view'); 
        break;
      }
    } 
  }

  switchViewMode(sortTitle: string, caseTitle: string): void {
    const url = `/schedules/${sortTitle}/${caseTitle}/`;
    this.private_location.replaceState(url, '');
    this.view_mode = ['view', 'add', 'edit'].indexOf(caseTitle);
    this.titleService.setTitle(this.title_prefix + ' - ' + caseTitle);
  }

  switchSortMode(sortTitle: string): void {
    let caseTitle = 'view';
    switch(this.view_mode) {
      case 0: { break; }
      case 1: { caseTitle = 'add'; break; }
      case 2: { caseTitle = 'edit'; break;}                    
    }
    this.router.navigate(['/schedules/' + sortTitle + '/' + caseTitle + '/.']); 
  }  

}
