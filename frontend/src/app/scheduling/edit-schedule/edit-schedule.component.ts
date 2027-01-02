import { inject, ChangeDetectorRef, Component, OnInit, OnDestroy, Inject, DOCUMENT, ChangeDetectionStrategy } from '@angular/core';
import { SchedulingService } from '../scheduling.service';
import { ViewPort } from '../models/viewport.model';
import { GanttChartComponent } from '../gantt-chart/gantt-chart.component'
import { FormBuilder, ReactiveFormsModule, FormsModule, FormGroup } from '@angular/forms';
import { Item, RowElement } from '../models/gantt-chart.model';
import { CdkDragStart, CdkDragEnd, DragDropModule } from '@angular/cdk/drag-drop';
import { Subscription } from 'rxjs';

import { navfields, apiresponses, buttonfields } from '../scheduling.enums'
import { tooltips, extrafields } from './edit-schedule.enums'
import { TooltipDirective } from '../../ui/tooltip.directive';
import { AppDialogDirective } from '../../ui/dialog/dialog.directive';
import { NgClass } from '@angular/common';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import dayjs from 'dayjs';
import { NotificationService } from '../../core/notification.service';
import { describeApiError } from '../../shared/api-error';
import { DatetimeFieldComponent } from '../../ui/datetime-field/datetime-field.component';

@Component({
    selector: 'app-edit-schedule',
    imports: [TooltipDirective, AppDialogDirective, NgClass, DragDropModule, ReactiveFormsModule, FormsModule, FontAwesomeModule, DatetimeFieldComponent], // FormsModule needed for NgModel
    templateUrl: './edit-schedule.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrls: ['../gantt-chart/gantt-chart.component.css', './edit-schedule.component.css']
})
export class EditScheduleComponent extends GanttChartComponent implements OnInit, OnDestroy {

  // CRUD feedback comes from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);

  name: string = 'EditSchedule';

  editForm: FormGroup | null = null;
  itemModel: Item = new Item();
  selectedItem: Item = new Item();
  edit_enabled: boolean = false;
  // `executing` drives the clear-button spinner only; CRUD feedback moved to
  // NotificationService (prompt 04, cluster C).
  executing: boolean = false;
  clear_show_toggle: boolean = false;

  clear_upcoming_items: boolean = true;
  clear_past_items: boolean = false;
  include_user_bookings: boolean = false;
  clear_runsheet_code: number = 0;
  clear_runsheet_id: number = 0;

  modal_active: boolean = false;

  ignore_click: boolean = false;

  drag_event: boolean = false;
  drop_event: boolean = false;

  master_subscription: Subscription = new Subscription();
  items_subscription: Subscription = new Subscription();
  viewport_subscription: Subscription = new Subscription();
  row_left_style_subscription: Subscription = new Subscription();

  extrafields = extrafields;
  navfields = navfields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  tooltips = tooltips;

  constructor(
    public override changeDetector: ChangeDetectorRef,
    schedulingService: SchedulingService,
    private formBuilder: FormBuilder,
    @Inject(DOCUMENT) private _doc: Document
  ) {
    super(changeDetector,schedulingService);
  }

  ngOnInit(): void {
    this.editForm = this.formBuilder.group({
      id: this.itemModel.id,
      object_id: this.itemModel.object_id,
      start: this.itemModel.start,
      stop: this.itemModel.end,
    })

    this.master_subscription = this.schedulingService.onMasterRefresh.subscribe(() => {
      this.process_input_master();
    });

    this.items_subscription = this.schedulingService.onItemsChange.subscribe((items: Item[]) => {
      this.items = items;
    });

    // receive changes to row left style
    this.row_left_style_subscription = this.schedulingService.onRowLeftStyleChange.subscribe((RowLeftStyle: string) => {
      this.RowLeftStyle = RowLeftStyle;
    });

    // receive changes to viewport
    this.viewport_subscription = this.schedulingService.onViewPortChange.subscribe((viewport: ViewPort) => {

      if (!this.viewport_update_self) {
        this.viewport = viewport;
        this.viewport_update_sibling = true;
        this.refresh();
      }
      else { this.viewport_update_self = false; }

    });
  }

  override ngOnDestroy(): void {
    super.ngOnDestroy();
    [this.master_subscription, this.items_subscription, this.row_left_style_subscription, this.viewport_subscription]
    .forEach(subscription => subscription?.unsubscribe());
  }

  editItem(rowelement: RowElement, item: Item) { // show edit form
    if (this.drag_event) return;
    if (this.ignore_click) { this.ignore_click = false; return; }
    if (!item || !rowelement) return;

    this.selectedItem = item;
    this.clear_runsheet_code = item.code;
    this.clear_runsheet_id = item.header_id;

    this.editForm?.patchValue({
      id: item.id,
      object_id: item.object_id,
      start: item.start.toDate().toLocaleString('sv').replace(' ', 'T'),
      stop: item.end.toDate().toLocaleString('sv').replace(' ', 'T'),
    });

    this.edit_enabled = true;
  }

  cancelEdit() {
    this.drag_event = false;
    this.edit_enabled = false;

    if (this.drop_event) {
      this.viewport.start = dayjs(this.viewport.start).startOf('day');
      this.viewport.end = dayjs(this.viewport.start).endOf('day');
      this.refreshView();
      this.creation_settings.last_update = new Date().toISOString().split('.')[0];
      this.processLastUpdate();
      this.drop_event = false;
    }
  }

  formatRunsheetCode(event: Event) {
    let user_input = parseInt((event.target as HTMLSelectElement).value);
    let new_value = Math.abs(Math.round(user_input))
    new_value = new_value < 1e9 ? new_value : 0;
    this.clear_runsheet_code = new_value;
  }

  formatDateTimeInput() {
    const startValue = this.editForm?.controls['start'].value;
    const stopValue = this.editForm?.controls['stop'].value;   
    if (!startValue || !stopValue) return;

    const [newStartValue,newStopValue] = this.schedulingService.limitDateTimeInputStartEnd(startValue,stopValue);

    setTimeout(() => { // Do not immediately change values to avoid self-interference
      this.editForm?.patchValue({
        start: newStartValue,
        stop: newStopValue,
      });
    }, 300);
  }

  submit() { // for editing item
    this.editForm?.markAllAsTouched();
    if (!this.editForm?.valid) { return; }
    this.drag_event = false;

    let formData = this.editForm?.getRawValue();
    
    if (Date.parse(formData['stop']) <= Date.parse(formData['start'])) {
      this.notify.fail(extrafields.err_inv);
      return
    }

    const original_start: string = formData['start'];
    const original_stop: string = formData['stop'];  

    formData['start'] = this.schedulingService.convertToUTCDateTime(formData['start'], this.timezone)
    formData['stop'] = this.schedulingService.convertToUTCDateTime(formData['stop'], this.timezone)

    this.drop_event = false;
    this.saving = true;

    formData['id'] = this.selectedItem.id;
    formData['object_type'] = this.selectedItem.object_type;

    this.schedulingService.editItem(formData).subscribe(
      {
        next: (res:any) => {
          this.notify.success(apiresponses.save_success);
          setTimeout(() => { this.saving = false; this.edit_enabled = false; }, 1000);

          // also update this.items
          this.items = this.items.filter(obj => obj.id !== formData['id']); // delete previous

          let newItem: Item = {
            id: res.id,
            user_id: res.user_id,
            header_id: res.header_id,
            code: res.code,
            prefix: res.prefix,
            user_booking: res.user_booking,
            previous_id: res.previous_id,
            name: res.name,
            object_id: res.object_id,
            object_type: res.object_type,
            start: dayjs(new Date(original_start)),
            end: dayjs(new Date(original_stop)),
            row_id: -1, // do not display by default
            blocked: false,
            resource_name: '',
            area: '',
          };

          newItem = this.findRow(newItem) // for override in child class

          this.items.push(newItem);
          this.schedulingService.itemsChange(this.items);

          this.viewport.start = dayjs(this.viewport.start).startOf('day');
          this.viewport.end = dayjs(this.viewport.start).endOf('day');

          this.refreshView();

          this.creation_settings.last_update = new Date().toISOString().split('.')[0];
          this.processLastUpdate();
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          setTimeout(() => { this.saving = false; }, 5000);
        },
      }
    );
  }

  findRow(item: Item) { // separate function so it can be overridden in child class
    item.row_id = this.getRowId(item);
    if (item.object_type === 2) item.row_id = this.row_elements.length-1;
    return item;
  }

  getRowId(item: Item): number {
    return this.row_elements.findIndex((element) => element.object_id === item.object_id && element.object_type === item.object_type);
  }  

  delItem(id: number, object_type: number, quick_delete: boolean) {
    this.drag_event = false;
    if (id <= 0) { return }
    this.saving = true;

    this.schedulingService.deleteItem({'id': id, 'object_type': object_type}).subscribe(
      {
        next: (res: any) => {
          if (!quick_delete) {
            this.notify.success(apiresponses.save_success);
            setTimeout(() => { this.saving = false; this.edit_enabled = false; }, 1000);
          }

          // also update this.items
          this.items.forEach((element, element_index) => {
            if (element.id == id) {
              this.items.splice(element_index,1);
            }
          });

          this.schedulingService.itemsChange(this.items);

          this.viewport.start = dayjs(this.viewport.start).startOf('day');
          this.viewport.end = dayjs(this.viewport.start).endOf('day');

          this.convertRowElements();
          this.togglePeriod(this.viewport.period_type, this.viewport.period_length);

          this.creation_settings.last_update = new Date().toISOString().split('.')[0];
          this.processLastUpdate();

          if (quick_delete) { this.saving = false; this.edit_enabled = false; }
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          setTimeout(() => { this.saving = false; }, 3000);
        },
      }
    );
  }

  clearSchedule(clear_switch: number) {
    this.executing = true;

    //let form: any = {};
    //form.clear_switch = clear_switch;

    let form: any = {'clear_switch': clear_switch };

    switch (clear_switch) {
      case 0: // clear all
        break;
      case 1: // clear items
        form['clear_upcoming_items'] = this.clear_upcoming_items;
        form['clear_past_items'] = this.clear_past_items;
        form['include_user_bookings'] = this.include_user_bookings;
        break;
      case 2: // clear runsheet
        form['clear_runsheet_code'] = this.clear_runsheet_code;
        break;
      default:
        return;
    }

    this.schedulingService.clearSchedule(form).subscribe(

      {
        next: (res: any) => {
          this.notify.success(apiresponses.clear_success);
          setTimeout(() => { this.executing = false; this.clear_show_toggle = false; }, 3000);

          switch (clear_switch) {
            case 0: // clear all
              this.items = this.items.filter(obj => (obj.blocked));
              break;
            case 1: // clear items
              if (this.clear_upcoming_items) {
                let filterCondition = (item: any) => dayjs().isAfter(item.start) || item.blocked;                
                if (!this.include_user_bookings) { filterCondition = (item: any) => dayjs().isAfter(item.start) || item.user_booking || item.blocked; }
                this.items = this.items.filter(filterCondition);
              }
              if (this.clear_past_items) {
                let filterCondition = (item: any) => dayjs().isBefore(item.end) || item.blocked;                
                if (!this.include_user_bookings) { filterCondition = (item: any) => dayjs().isBefore(item.end) || item.user_booking || item.blocked; }
                this.items = this.items.filter(filterCondition);
              }
              break;
            case 2: // clear runsheet
              this.items = this.items.filter(obj => obj.code != this.clear_runsheet_code);
              break;
            default:
              return;
          }       

          this.schedulingService.itemsChange(this.items);

          this.viewport.start = dayjs(this.viewport.start).startOf('day');
          this.viewport.end = dayjs(this.viewport.start).endOf('day');

          this.convertRowElements();
          this.togglePeriod(this.viewport.period_type, this.viewport.period_length);

          this.creation_settings.last_update = new Date().toISOString().split('.')[0];
          this.processLastUpdate();
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.clear_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          setTimeout(() => { this.executing = false; }, 5000);
        },
      }
    );
  }

  mouseIn(id: number) {
    // show overflow for a while after hover; ability to reach adjacemt items which cannot be done with hover
    const item = this.items.find(obj => obj.id === id);
    if (!item) return;
    item.cssClass = "show-overflow";
    setTimeout(() => { if (item) { item.cssClass = ""; } }, 10000); // max show time in case of no mouse out
  }

  mouseOut(id: number) {
    const item = this.items.find(obj => obj.id === id);
    if (!item) return;
    setTimeout(() => { if (item) { item.cssClass = ""; } }, 3000);
  }

  modal_mode_on() { this.modal_active = true; }
  modal_mode_off() { this.modal_active = false; }
  toggle_clear_mode() { this.clear_show_toggle = !this.clear_show_toggle; }

  // clicking on this element triggers event slightly earlier
  // can prevent action through ignore_click boolean
  ignoreClickSelect(event: any) { this.ignore_click = true; }
  drag(event: CdkDragStart) { this.drag_event = true; }

  drop(event: CdkDragEnd) {
    if (!this.drag_event) return;

    this.drop_event = true;

    const resource: RowElement = event.source.data[0]
    let item: Item = event.source.data[1]
    const duration = item.end.diff(item.start)

    this.clear_runsheet_code = item.code;
    this.clear_runsheet_id = item.header_id;
    this.selectedItem = item;

    const parent = this._doc.getElementById('schedule-item-space-edit');

    if (!parent) return;

    const parent_rect = parent.getBoundingClientRect();
    const left = event.source.element.nativeElement.getBoundingClientRect().left;
    
    // calculate selected time and date based on x-coordinate
    let x = Math.round(left) - Math.round(parent_rect.left);
    const width = Math.round(parent_rect.right - parent_rect.left);
    const leftMinuteDiff = (x / width) * this.viewport.currentPeriodMinuteDiff
    let _start = this.viewport.start.add(leftMinuteDiff, 'minutes');

    // round to nearest 15 minute interval
    let minutes: number = _start.get('minute');
    const rounded_minutes = (((minutes + 7.5) / 15 | 0) * 15) % 60;
    _start = dayjs(_start).set('minute', rounded_minutes);
    if (rounded_minutes == 0 && minutes > 30) { _start = _start.add(1, 'h'); }
    const _end = _start.add(duration);

    this.editForm?.patchValue({
      id: item.id,
      object_id: item.object_id,
      start: _start.format('YYYY-MM-DDTHH:mm'),
      stop: _end.format('YYYY-MM-DDTHH:mm'),
    });

    this.edit_enabled = true;
  }
}

