import { inject, ChangeDetectorRef, Component, OnInit, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { SchedulingService } from '../scheduling.service';
import { ViewPort } from '../models/viewport.model';
import { GanttChartComponent } from '../gantt-chart/gantt-chart.component'
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { Item } from '../models/gantt-chart.model';
import { Subscription } from 'rxjs';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { AppDialogDirective } from '../../ui/dialog/dialog.directive';
import { NgClass } from '@angular/common';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { NotificationService } from '../../core/notification.service';

import dayjs from 'dayjs';
import minMax from 'dayjs/plugin/minMax';
dayjs.extend(minMax);

import { navfields, apiresponses, buttonfields } from '../scheduling.enums'
import { extrafields } from './make-bookings.enums'
import { describeApiError } from '../../shared/api-error';
import { DatetimeFieldComponent } from '../../ui/datetime-field/datetime-field.component';

@Component({
    selector: 'app-make-booking',
    imports: [TooltipDirective, AppDialogDirective, NgClass, ReactiveFormsModule, FontAwesomeModule, DatetimeFieldComponent],
    templateUrl: './make-booking.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrls: ['../gantt-chart/gantt-chart.component.css', './make-booking.component.css']
})
// inherit both component and CSS from GanttChartComponent
export class MakeBookingComponent extends GanttChartComponent implements OnInit, OnDestroy {

  // CRUD feedback comes from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);

  name: string = 'MakeBooking';

  editForm: FormGroup | null = null;
  itemModel: Item = new Item;
  selected_id: number = -1;
  selected_code: string = '';
  ignore_click: boolean = false;
  resource_selected: boolean = false;
  selected_resource_name: string = extrafields.none;
  selected_resource_class: string = '';
  position_selected: boolean = false;

  modal_active: boolean = false;

  master_subscription: Subscription = new Subscription();
  items_subscription: Subscription = new Subscription();
  viewport_subscription: Subscription = new Subscription();
  row_left_style_subscription: Subscription = new Subscription();

  extrafields = extrafields;
  navfields = navfields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;

  constructor(
    public override changeDetector: ChangeDetectorRef,
    schedulingService: SchedulingService,
    public formBuilder: FormBuilder,
  ) {
    super(changeDetector,schedulingService);
  }

  ngOnInit(): void {

    this.editForm = this.formBuilder.group({
      id: this.itemModel.id,
      code: [this.itemModel.code, {
        updateOn: 'blur',
        validators: [Validators.required, Validators.pattern("^[0-9]*$")],
      }],
      previous_id: [this.itemModel.previous_id, {
        updateOn: 'blur',
        validators: [Validators.required, Validators.pattern("^[0-9]*$")],
      }],
      start: this.itemModel.start,
      stop: this.itemModel.end,
      object_type: this.itemModel.object_type,
      object_id: this.itemModel.object_id,
      user_booking: this.itemModel.user_booking,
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

  formatDateTimeInput(): void {
    const startValue = this.editForm?.controls['start'].value;
    const stopValue = this.editForm?.controls['stop'].value;   
    if (!startValue || !stopValue) return;

    const [newStartValue,newStopValue] = this.schedulingService.limitDateTimeInputStartEnd(startValue,stopValue);

    setTimeout(() => { // Do not immediately change values to avoid self-interference
      this.editForm?.patchValue({start: newStartValue,stop: newStopValue});
    }, 300);
  }

  get code() { return this.editForm?.get('code'); }
  get previous_id() { return this.editForm?.get('previous_id'); }
  get user_booking() { return this.editForm?.get('user_booking'); }

  toggle_user_booking(): void {
    this.user_booking?.setValue(!this.user_booking.value);
    this.user_booking?.markAsTouched();
  }

  submit(): void {

    this.editForm?.markAllAsTouched();

    if (!this.editForm?.valid) { return; }

    let formData = this.editForm?.getRawValue();

    if (formData['stop'] <= formData['start']) {
      this.setError(extrafields.err_inv);
      return;
    }

    let original_start: string = formData['start'];
    let original_stop: string = formData['stop'];
    formData['start'] = this.schedulingService.convertToUTCDateTime(formData['start'], this.timezone);
    formData['stop'] = this.schedulingService.convertToUTCDateTime(formData['stop'], this.timezone);
    formData['previous_id'] = formData['previous_id'] - 1;

    if (formData['previous_id'] < 0) {
      this.setError(extrafields.err_step);
      return;
    }

    // if not staff or admin, it has to be a user booking
    if (this.disabled) { formData['user_booking'] = true; }    

    const validationErrors = [];
    if (!this.resource_selected) validationErrors.push(extrafields.err_fac);
    if (!formData['code']) validationErrors.push(extrafields.err_code);

    if (validationErrors.length > 0) {
      this.setError(validationErrors.join(' | '));
      return;
    }

    formData = this.checkForm(formData); // for override in child class

    this.saving = true;

    this.schedulingService.addItem(formData).subscribe(

      {
        next: (res: any) => {
          this.notify.success(apiresponses.save_success);
          setTimeout(() => { this.saving = false; this.position_selected = false; }, 1000);

          if (!res) return;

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

          if (newItem.row_id === -1) newItem.row_id = this.row_elements.length - 1; // show as wait item

          this.items.push(newItem);
          this.schedulingService.itemsChange(this.items);

          this.viewport.start = dayjs(this.viewport.start).startOf('day');
          this.viewport.end = dayjs(this.viewport.start).endOf('day');

          this.refreshView();

          this.creation_settings.last_update = new Date().toISOString().split('.')[0];
          this.processLastUpdate();
        },
        error: (err) => {
          this.setError(describeApiError(err, apiresponses.noresponse));
          setTimeout(() => { this.saving = false; }, 3000);
        },
      }
    );

  }

  setError(error: string): void {
    // Errors historically rendered under the save_fail label; keep that message.
    this.notify.fail(`${apiresponses.save_fail}: ${error}`);
  }

  checkForm(input: {}): {} { // for override in child class
    return input;
  }

  findRow(item: Item): Item { // separate function so it can be overridden in child class
    this.row_elements.forEach((element, element_index) => { // find row_id
      if (element.object_id == item.object_id && element.object_type == item.object_type) {
        item.row_id = element_index;
      }
    });
    return item;
  }

  clickSelect(event: MouseEvent): void {
    if (this.ignore_click) { this.ignore_click = false; return; }
    if (this.toggle_period_function_used) { this.toggle_period_function_used = false; return; }
    
    this.position_selected = true;
    const target = (event.target as HTMLSelectElement);    
    let rect = target.getBoundingClientRect();

    // calculate selected time and date based on x-coordinate
    let x = event.clientX - Math.round(rect.left);
    let width = Math.round(rect.right - rect.left);
    let leftMinuteDiff = (x / width) * this.viewport.currentPeriodMinuteDiff
    let _start = this.viewport.start.add(leftMinuteDiff, 'minutes');

    // round to nearest 15 minute interval
    let minutes: number = _start.get('minute');
    let rounded_minutes = (((minutes + 7.5) / 15 | 0) * 15) % 60;
    _start = dayjs(_start).set('minute', rounded_minutes);
    if (rounded_minutes == 0 && minutes > 30) { _start = _start.add(1, 'h'); }
    let _end = _start.add(1, 'hours');

    // calculate selected resource based on y-coordinate
    let parent_rect = target?.parentElement?.getClientRects()[0]
    let y = event.clientY;

    let prev = parent_rect?.top;
    let next = prev;

    let start = _start.format('YYYY-MM-DDTHH:mm');
    let stop = _end.format('YYYY-MM-DDTHH:mm');

    if(prev && next) this.patchForm(y, prev, next, start, stop);
    this.resource_selected = true;
    this.selected_resource_class = 'selected-transition';
    
    setTimeout(() => { this.selected_resource_class = ''; }, 1000);
  }

  patchForm(y: number, prev: number, next: number, start: typeof dayjs, stop: typeof dayjs): void {
    let object_id: number = 0;
    let object_type: number = 0;

    this.rowItems.forEach((element) => {
      next += element.minRowHeight;

      if (prev < y && y < next) {
        object_id = element.row_element.object_id;
        object_type = element.row_element.object_type;
        this.selected_resource_name = element.row_element.name;
      }

      prev = next;
    });

    if (object_type === 2) object_id = 0;

    this.editForm?.patchValue({
      start: start,
      stop: stop,
      object_id: object_id,
      object_type: object_type,
      user_booking: true,
    });
  }

  // clicking on this element triggers event slightly earlier
  // can prevent action through ignore_click boolean
  ignoreClickSelect(event: MouseEvent): void {
    this.ignore_click = true;
  }

  endClickSelect(): void {
    this.position_selected = false;
  }

  modal_mode_on(): void {
    this.modal_active = true;
  }

  modal_mode_off(): void {
    this.modal_active = false;
  }

  increaseCode(): void {
    let newValue = (this.code?.value || 0) + 1;
    if (this.code?.value <= 0) newValue = 0;    
    this.code?.setValue(newValue);
    this.code?.markAsTouched();
  }

  decreaseCode(): void {
    let newValue = (this.code?.value || 0) - 1;
    if (this.code?.value <= 0) newValue = 0;
    this.code?.setValue(newValue);
    this.code?.markAsTouched();
  }

  increasePreviousID(): void {
    let newValue = (this.previous_id?.value || 0) + 1;
    if (this.code?.value <= 0) newValue = 0;    
    this.previous_id?.setValue(newValue);
    this.previous_id?.markAsTouched();
  }

  decreasePreviousID(): void {
    let newValue = (this.previous_id?.value || 0) - 1;
    if (this.code?.value <= 0) newValue = 0;
    this.previous_id?.setValue(newValue);
    this.previous_id?.markAsTouched();
  }
}

