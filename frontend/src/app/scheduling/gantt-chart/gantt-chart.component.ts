import { ChangeDetectorRef, Component, Input, ElementRef, ViewChild, NgZone, inject, ChangeDetectionStrategy, OnDestroy } from '@angular/core';
import { SchedulingService } from '../scheduling.service';
import {
  HeaderDetails,
  Header,
  ItemMeta,
  Item,
  RowItem,
  RowElement,
  SchedulePeriod
} from '../models/gantt-chart.model';
import { ViewPort } from '../models/viewport.model';
import { ScheduleCreation } from '../models/schedule-creation.model';
import { buttonfields } from '../scheduling.enums'

// new way of importing dayjs
import dayjs from 'dayjs';
import minMax from 'dayjs/plugin/minMax';
import localizedFormat from 'dayjs/plugin/localizedFormat';
import customParseFormat from 'dayjs/plugin/customParseFormat';
dayjs.extend(minMax);
dayjs.extend(localizedFormat);
dayjs.extend(customParseFormat);

@Component({
    selector: 'app-gantt-chart',
    imports: [],
    template: '',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './gantt-chart.component.css'
})
export class GanttChartComponent implements OnDestroy { // destroy for cancelling subscription to shared methods/variables
  // sets position of table element in HTML template
  @ViewChild('row_td') set elementRef(elementRef: ElementRef) {
    if (elementRef) { // if defined (not display none)
      if (elementRef.nativeElement.clientWidth) { // if td width is more than 0 pixels
        let _RowLeftStyle: string = elementRef.nativeElement.clientWidth + 'px';
        if (_RowLeftStyle != this.RowLeftStyle) { // if value has changed
          this.RowLeftStyle = _RowLeftStyle;

          setTimeout(() => { // give some time to disable chart, then change it and re-enable
            this.schedulingService.rowLeftChange(this.RowLeftStyle);
          }, 300);
        }
      }
    }
    // needed to avoid error message regarding 'change after it had been checked'
    this.changeDetector.detectChanges();
  }

  @Input() locale: string = 'en-GB';
  @Input() timezone: string = 'Europe/Amsterdam';
  @Input() disabled: boolean = true;
  @Input() currentTime: any;  // dayjs object implicitly has any type
  @Input() creation_settings: ScheduleCreation = new ScheduleCreation;
  @Input() tools: RowElement[] = [];
  @Input() operators: RowElement[] = [];
  items: Item[] = [];
  @Input() row_elements: RowElement[] = [];
  @Input() api_response: boolean = false;
  @Input() areas: string[] = [];
  viewport: ViewPort = new ViewPort;
  viewport_update_self: boolean = false;
  viewport_update_sibling: boolean = false;

  // `saving` drives the save-button spinner only; the CRUD feedback flags moved
  // to NotificationService (prompt 04, cluster C).
  saving: boolean = false;

  showCurrentTime: boolean = true;
  minRowHeight: number = 50;

  currentTimeIndicatorPosition: string = '';
  currentTimeVisibility: string = 'visible';
  currentTimeTitle: string = '';
  RowLeftStyle: string = '0';
  headers: Header[] = []; // headers of table columns representing days or dates
  rowItems: RowItem[] = []; // schedule items due for showing within currently selected period
  any_scheduled_items: boolean = false;

  colors: string[] = ['success-dark', 'primary-dark', 'link-dark', 'info-dark', 'warning-dark', 'danger-dark',
    'success', 'primary', 'link', 'info', 'warning', 'danger'];
  header_colors: string[] = ['link-light', 'light']
  periods: SchedulePeriod[] = [];  
  last_update: string = '01/01/90, 00:00';

  toggle_period_activate: boolean = false;
  toggle_period_function_used: boolean = false;
  api_response_attempt: number = 0;
  intervalID: any; // cannot find proper type but it works

  constructor(
    public changeDetector: ChangeDetectorRef,
    public schedulingService: SchedulingService,    
  ) {
    // move actions to constructor so that inheriting components can do OnInit
    this.periods.push(new SchedulePeriod("1 day", 60, 1, ['ddd DD MMM', 'HH']))
    this.periods.push(new SchedulePeriod("3 days", (60 * 3), 3, ['ddd DD MMM', 'HH']))
    this.periods.push(new SchedulePeriod("1 week", 1440, 7, ['MMM YYYY', 'DD ddd']))
    this.periods.push(new SchedulePeriod("2 weeks", 1440, 14, ['MMM YYYY', 'DD ddd']))

    // run loop outside angular to enable timely build process
    const ngZone = inject(NgZone);
    ngZone.runOutsideAngular(() => {
      this.intervalID = setInterval(() => this.process_input_master_loop(), 500);
    });     
  }

  ngOnDestroy(): void {
    // The loop self-clears once the API answered, but a destroyed component must
    // not leave the interval running (prompt 03 B3).
    if (this.intervalID !== undefined) {
      clearInterval(this.intervalID);
    }
  }

  process_input_master_loop(): void {    
    this.api_response_attempt += 1;

    if(this.api_response_attempt > 100) { 
      clearInterval(this.intervalID); // stop setInterval loop started in constructor
      return;
    } 

    if (this.api_response) {
      clearInterval(this.intervalID); // stop setInterval loop started in constructor
      this.process_input_master();
      return;
    }
  }

  process_input_master(): void {     
    this.processLastUpdate();
    this.viewport.area = buttonfields.selectall;
    setTimeout(() => { this.refresh(); }, 200); // timeout for more consistent transition    
  }

  printStartEnd(): string {
    if (this.viewport.single_workday) return this.viewport.start.toDate().toLocaleString(this.locale, { day: '2-digit', month: '2-digit', year: '2-digit' });
    const start = this.viewport.start.toDate().toLocaleString(this.locale, { day: '2-digit', month: '2-digit' });
    const end = this.viewport.end.toDate().toLocaleString(this.locale, { day: '2-digit', month: '2-digit', year: '2-digit' });
    return `${start} - ${end}`;
  }

  toggleHours(toggle_businesshours: boolean): void {
    this.viewport.businesshours = toggle_businesshours;
    this.viewport.start = this.viewport.start.startOf('day'); // reset needed for CSS calculation
    this.changePeriod(this.viewport.currentPeriod);
  }

  toggleDaySegment(toggle_day_all: boolean,toggle_day_segment: boolean): void {
    this.viewport.day_all = toggle_day_all;
    this.viewport.day_segment = toggle_day_segment;
    this.viewport.start = this.viewport.start.startOf('day'); // reset needed for CSS calculation
    this.changePeriod(this.viewport.currentPeriod);
  }

  togglePeriod(toggle_period_type: boolean, toggle_period_length: boolean): void {
    this.viewport.period_type = toggle_period_type;
    this.viewport.period_length = toggle_period_length;

    let index = 0; // default is 1 day

    if (toggle_period_type) { // if viewport.period_type is days
      index = !toggle_period_length ? 1 : index;
    }
    else { // if viewport.period_type is weeks
      index = toggle_period_length ? 2 : 3;
    }

    const period = this.periods[index];
    this.viewport.start = this.viewport.start.startOf('day'); // reset needed for CSS calculation
    this.changePeriod(period);
  }

  getColor(index: number): string {
    return `has-background-${this.colors[this.colors.length % index]}`;
  }

  // convert row element input (tools/operators) into row items for display
  convertRowElements(): void {     
    this.rowItems = new Array<RowItem>();

    this.row_elements.forEach(row_element => {
      const perRowItem = new RowItem();
      perRowItem.row_element = row_element;
      perRowItem.minRowHeight = this.minRowHeight;
      this.rowItems.push(perRowItem);
    });
  }

  // change to different period
  changePeriod(period: SchedulePeriod): void {
    this.viewport.currentPeriod = period;
    const _start = this.viewport.start; // start at current day

    this.viewport.single_workday = false;
    if (this.viewport.currentPeriod.timeFrameOverall <= 1) {
      this.viewport.single_workday = true;

      // Exclude endOf if period is less than 1 day
      this.viewport.end = dayjs(_start).add(this.viewport.currentPeriod.timeFrameOverall,'days');

      if (this.viewport.businesshours && (this.creation_settings.start_time !== this.creation_settings.end_time)) {
        const startHour = +this.creation_settings.start_time.split(':')[0];
        this.viewport.start = this.viewport.start.add(startHour, 'hours'); // have to use whole hours only; previous/next will break otherwise

        let endHour = +this.creation_settings.end_time.split(':')[0];
        const endMinute = +this.creation_settings.end_time.split(':')[1];
        if (endMinute > 0) endHour += 1;
        this.viewport.end = this.viewport.end.subtract(24 - endHour, 'hours');
      }

      if (!this.viewport.day_all) {
        if (this.viewport.day_segment) { // AM hours only
          this.viewport.end = dayjs(_start).add(this.viewport.currentPeriod.timeFrameOverall, 'days').subtract(12, 'hours');
        }
        else { // PM hours only
          this.viewport.start = this.viewport.start.startOf('day').add(12, 'hours');
        }
      }

      // sanity check; can happen in case of different timezones
      if (this.viewport.end.isBefore(this.viewport.start)) {
        this.viewport.end = this.viewport.end.add(1, 'days')
      }
    }
    else {
      // CSS calculation for more than 1 day requires endOF
      this.viewport.end = dayjs(_start).add(this.viewport.currentPeriod.timeFrameOverall-1,'days').endOf('day');
    }

    // is used later for CSS positional calculations
    this.viewport.currentPeriodMinuteDiff = Math.abs(this.viewport.start.diff(this.viewport.end,'minutes'));

    // make headers for the current time period
    this.headers = this.viewport.currentPeriod.timeFrameHeaders.map((element: string, index: number) => this.getDatesBetweenTwoDates(element));

    if (this.viewport.single_workday) {// do not show last item / first hour of next day
      this.headers[0].headerDetails.pop()
      this.headers[1].headerDetails.pop()
    }

    this.loadItemsIntoRowItems();
    this.showCurrentTimeIndicator();

    // only send viewport if change came from current sibling
    if (!this.viewport_update_sibling) { this.viewport_update_self = true; this.schedulingService.viewportChange(this.viewport); }

    this.viewport_update_sibling = false; // reset value
    
  }

  // B13 (DST) FIXED: one header row built from calendar slices aligned with the
  // viewport's real-minutes axis. Granularity comes from the format token
  // ('HH' → hours, 'DD ddd'/'ddd DD MMM' → calendar days, 'MMM YYYY' → calendar
  // months). Each cell records the slice's real elapsed minutes (`spanMinutes`),
  // which the header flex rows use as flex-grow — so a 23/25-hour DST day
  // renders narrower/wider and stays aligned with the item axis (`itemMetaCal`),
  // which already uses real minutes. This replaces the old fixed
  // `timeFramePeriod`-minute step + colspan-merge arithmetic that duplicated
  // or omitted columns (and shifted every later label) around changeovers.
  getDatesBetweenTwoDates(format: string): Header {
    const dates: Header = new Header();
    const start = this.viewport.start;
    const end = this.viewport.end;

    // granularity implied by the format tokens themselves
    const unit: 'hour' | 'day' | 'month' =
      format.includes('H') ? 'hour' : format.includes('D') ? 'day' : 'month';

    let cursor =
      unit === 'hour' ? dayjs(start) :
      unit === 'day' ? dayjs(start).startOf('day') :
      dayjs(start).startOf('month');
    let iter: number = 0;

    // continue until we reach end date; have iter to prevent any infinite loops
    while ((cursor.isBefore(end) || cursor.isSame(end)) && iter < 1000) {
      const sliceStart = cursor.isBefore(start) ? start : cursor;
      const next =
        unit === 'hour' ? cursor.add(1, 'hour') :
        unit === 'day' ? cursor.add(1, 'day') :
        cursor.add(1, 'month');
      const sliceEnd = next.isAfter(end) ? end : next;
      const spanMinutes = Math.max(0, sliceEnd.diff(sliceStart, 'minutes'));

      dates.headerDetails.push(new HeaderDetails(
        cursor.locale(this.locale).format(format).toString(), 1, spanMinutes));

      cursor = next;
      iter++;
    }

    return dates;
  }

  loadItemsIntoRowItems(): void {
    const itemMetas = new Array<ItemMeta>();
    this.any_scheduled_items = false;

    // set meta-data for each input row_item
    this.rowItems.forEach(element => {
      element.itemMetas = new Array<ItemMeta>();
      element.minRowHeight = this.minRowHeight;

      // for each row_item check all items
      this.items.filter(i => {
        // if item belongs to row_item
        if (i.row_id === element.row_element.id) {
          let itemMeta = new ItemMeta();
          itemMeta.item = i;

          // if item falls within current period, then load it into row_items
          if (itemMeta.item.start <= this.viewport.end && itemMeta.item.end >= this.viewport.start) {
            itemMeta = this.itemMetaCal(itemMeta);
            element.itemMetas.push(itemMeta);
            itemMetas.push(itemMeta);
            if (!this.any_scheduled_items) { this.any_scheduled_items = true; }
          }
        }
      });
    });

    const sortedItems = itemMetas.reduce((sortItems: any, itemMeta: ItemMeta) => {
      // find index within row_items where ID of row_item and input item match
      const index = this.rowItems.findIndex(rowItem => rowItem.row_element.id === itemMeta.item.row_id);
      if (!sortItems[index]) sortItems[index] = [];    
      sortItems[index].push(itemMeta);      
      return sortItems;
    }, {});

    this.calCssTop(sortedItems);
  }

  refreshView() {
    this.convertRowElements();
    this.changePeriod(this.viewport.currentPeriod);
  }

  itemMetaCal(itemMeta: ItemMeta) { // calculate position and width of items
    const foundStart = dayjs.max(itemMeta.item.start, this.viewport.start);
    const foundEnd = dayjs.min(itemMeta.item.end, this.viewport.end);

    let widthMinuteDiff = Math.abs(foundStart.diff(foundEnd, 'minutes'));
    let leftMinuteDiff = foundStart.diff(this.viewport.start, 'minutes');

    itemMeta.cssLeft = (leftMinuteDiff / this.viewport.currentPeriodMinuteDiff) * 100;
    itemMeta.cssWidth = (widthMinuteDiff / this.viewport.currentPeriodMinuteDiff) * 100;

    if (itemMeta.item.start >= this.viewport.start) itemMeta.isStart = true;
    if (itemMeta.item.end <= this.viewport.end) itemMeta.isEnd = true;

    return itemMeta;
  }

  calCssTop(sortedItems: any) { // calculate row heights
    for (const prop of Object.keys(sortedItems)) {
      for (let i = 0; i < sortedItems[prop].length; i++) {
        let elemBottom;
        const elem = sortedItems[prop][i];

        for (let prev = 0; prev < i; prev++) {
          const prevElem = sortedItems[prop][prev];
          const prevElemBottom = prevElem.cssTop + this.minRowHeight;
          elemBottom = elem.cssTop + this.minRowHeight;

          if ((
            (prevElem.item.start <= elem.item.start && elem.item.start < prevElem.item.end) ||
            (prevElem.item.start < elem.item.end && elem.item.end <= prevElem.item.end) ||
            (prevElem.item.start >= elem.item.start && elem.item.end >= prevElem.item.end)
          ) && (
              (prevElem.cssTop <= elem.cssTop && elem.cssTop <= prevElemBottom) ||
              (prevElem.cssTop <= elemBottom && elemBottom <= prevElemBottom)
            )) {
            elem.cssTop = prevElemBottom + 1;
            prev = 0;
          }
        }

        elemBottom = elem.cssTop + this.minRowHeight;

        if (this.rowItems[Number(prop)] && elemBottom > this.rowItems[Number(prop)].minRowHeight) {
          this.rowItems[Number(prop)].minRowHeight = elemBottom;
        }
      }
    }
  }

  showCurrentTimeIndicator = () => {
    if (this.currentTime >= this.viewport.start && this.currentTime <= this.viewport.end) {
      this.currentTimeVisibility = 'visible';
      const minuteDiffFromStart = Math.abs(this.viewport.start.diff(this.currentTime, 'minutes'));
      this.currentTimeIndicatorPosition = `${((minuteDiffFromStart / this.viewport.currentPeriodMinuteDiff) * 100).toFixed(2)}%`;      

      // convert dayjs to Date for output in locale format; no conversion in timezone needed
      this.currentTimeTitle = this.currentTime.toDate().toLocaleString(this.locale, { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' });
    }
    else {
      this.currentTimeVisibility = 'hidden';
    }
  }

  gotoToday() {
    this.viewport.start = dayjs(this.currentTime).startOf('day');
    this.changePeriod(this.viewport.currentPeriod);
  }

  nextPeriod() {
    this.viewport.start = this.viewport.start.startOf('day').add(this.viewport.currentPeriod.timeFrameOverall,'days'); //'minutes');
    this.changePeriod(this.viewport.currentPeriod);
  }

  previousPeriod() {
    this.viewport.start = this.viewport.start.startOf('day').subtract(this.viewport.currentPeriod.timeFrameOverall,'days'); //'minutes');
    this.changePeriod(this.viewport.currentPeriod);
  }

  processLastUpdate() {
    // Create Date object with UTC timezone implied by adding 'Z'
    const date = new Date(`${this.creation_settings.last_update}Z`);
    this.last_update = date.toLocaleString(this.locale, {
      timeZone: this.timezone,
      day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit'
    });
  }

  refresh() {
    this.viewport.start = dayjs(this.viewport.start).startOf('day');
    this.viewport.end = dayjs(this.viewport.start).endOf('day');
    this.viewport.areas = this.areas;

    this.convertRowElements();

    if (!this.viewport.currentPeriod) this.changePeriod(this.periods[0]);
    else this.changePeriod(this.viewport.currentPeriod);
  }

  onMouseDown(event: MouseEvent): void {
    if (event.button === 0) this.toggle_period_activate = true;
  }

  onMouseUp(event: MouseEvent): void {
    if (event.button === 0) this.toggle_period_activate = false;
  }

  onMouseWheel(event: WheelEvent): void {
    // sanity check / ignore horizontal scroll / only do something if left mouse button is pressed down
    if (event.type !== 'wheel' || event.deltaY === 0 || !this.toggle_period_activate) return;
    event.preventDefault(); // prevent vertical window scroll
    const target = (event.target as HTMLSelectElement);
    this.toggle_period_function_used = true;

    if (event.deltaY < 0) { // zoom-in

      if (!this.viewport.period_type && !this.viewport.period_length) {
        this.viewport.period_length = true;
        this.togglePeriod(this.viewport.period_type, this.viewport.period_length);
        return
      }
      
      if (!this.viewport.period_type && this.viewport.period_length) {
        this.viewport.period_type = true;
        this.viewport.period_length = false;
        this.togglePeriod(this.viewport.period_type, this.viewport.period_length);
        return
      }

      if (this.viewport.period_type && !this.viewport.period_length) {
        this.viewport.period_length = true;
        this.togglePeriod(this.viewport.period_type, this.viewport.period_length);
        return
      }
      
      // zoom to business hours, AM or PM
      if (this.viewport.day_all) {
        if (this.creation_settings.start_time != this.creation_settings.end_time && this.viewport.businesshours == false) {
          this.viewport.businesshours = true;
          this.toggleHours(this.viewport.businesshours)
          return
        }
        else if(event.target){
          let rect = target.getBoundingClientRect();

          if (!target.id.includes('schedule-item-space-')) {
            const _rect = target?.parentElement?.getBoundingClientRect();
            if(_rect) rect = _rect;
          }

          // calculate selected time and date based on x-coordinate
          const x = event.clientX - Math.round(rect.left);
          const width = Math.round(rect.right - rect.left);
          const leftMinuteDiff = (x / width) * this.viewport.currentPeriodMinuteDiff
          const time = this.viewport.start.add(leftMinuteDiff, 'minutes');
          const noon = this.viewport.start.startOf('day').add(12, 'hours');
          time.isBefore(noon) ? this.viewport.day_segment = true : this.viewport.day_segment = false
          this.viewport.day_all = false;
          this.toggleDaySegment(this.viewport.day_all, this.viewport.day_segment);
          return
        }
      }
    }
    else { // zoom-out
      if (this.viewport.period_type && this.viewport.period_length) {
        if (this.viewport.day_all) {
          if (this.creation_settings.start_time != this.creation_settings.end_time && this.viewport.businesshours == true) {
            this.viewport.businesshours = false;
            this.toggleHours(this.viewport.businesshours)
            return
          }
          else {
            this.viewport.period_length = false;
            this.togglePeriod(this.viewport.period_type, this.viewport.period_length);
            return
          }
        }
        else {
          this.viewport.day_all = true;

          this.toggleDaySegment(this.viewport.day_all, this.viewport.day_segment);
          return
        }
      }
      
      if (this.viewport.period_type && !this.viewport.period_length) {
        this.viewport.period_type = false;
        this.viewport.period_length = true;
        this.togglePeriod(this.viewport.period_type, this.viewport.period_length);
        return
      }
      
      if (!this.viewport.period_type && this.viewport.period_length) {
        this.viewport.period_length = false;
        this.togglePeriod(this.viewport.period_type, this.viewport.period_length);
        return
      }
    }
  }

  scroll(element: HTMLElement) {
    element.scrollIntoView();
  }

  onAreaSelectChange(value: string) {
    this.viewport.area = value;
    this.viewport_update_self = true;
    this.schedulingService.viewportChange(this.viewport); 
  }

  filterRowItems() {
    if (!this.viewport.area.length || this.viewport.area == buttonfields.selectall) { return this.rowItems; }

    const filtered_rowItems: RowItem[] = this.rowItems.filter(
      rowItem => !rowItem.row_element.area.length || this.viewport.area == rowItem.row_element.area
    )

    return filtered_rowItems;
  }
}
