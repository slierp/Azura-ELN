import { inject, Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { FormPayload } from '../../core/api-types';
import { boolArrayToInt, intToBoolArray } from '../../core/date-utils';
import { FormBuilder, ReactiveFormsModule, FormGroup, Validators } from '@angular/forms';
import { ResourcesService } from '../resources.service';
import { Tool, ConfirmDelete } from '../models/tool.model';
import { navfields, apiresponses, buttonfields, privileges, days, days_s } from '../resources.enums';
import { tooltips, extrafields, placeholders } from './tools.enums';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RouterLink } from '@angular/router';
import { NgClass } from '@angular/common';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { EmptyStateComponent } from '../../layout/empty-state/empty-state.component';
import { SkeletonTableComponent } from '../../layout/skeleton-table/skeleton-table.component';
import { NotificationService } from '../../core/notification.service';
import { RefreshGuardService } from '../../core/refresh-guard.service';
import { describeApiError } from '../../shared/api-error';
import { TimeFieldComponent } from '../../ui/time-field/time-field.component';

@Component({
    selector: 'app-tools',
    imports: [
        TooltipDirective, FontAwesomeModule, RouterLink, NgClass, ReactiveFormsModule,
        PageShellComponent, EmptyStateComponent, SkeletonTableComponent, TimeFieldComponent
    ],
    providers: [RefreshGuardService],
    templateUrl: './tools.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './tools.component.css'
})
export class ToolsComponent implements OnInit {
  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);
  // CRUD feedback + refresh cooldown come from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);
  public readonly refreshGuard = inject(RefreshGuardService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  tools: Tool[] = [];
  toolModel: Tool = new Tool();
  addToolForm: FormGroup | null = null;
  editToolForms: FormGroup[] = [];

  // `saving` drives the save-button spinner only; the CRUD feedback flags
  // (read_success/save_success/save_fail) and the refresh cooldown moved to the
  // cluster C services (prompt 04).
  saving: boolean = false;

  customization: boolean = false; // enter customization interface
  customization_object: number = -1; // object to add customization to

  day_names: string[] = Object.values(days_s);
  day_names_full: string[] = Object.values(days);
  week_days_checkboxes: boolean[][] = [];

  disabled: boolean = false;
  hide_inactive: boolean = false;
  // First-response flag so the screen can show <app-skeleton-table> while the
  // inventory loads (prompt 07): the table only renders once data (or an
  // error) has arrived, exactly as before.
  api_response: boolean = false;
  confirm_delete: ConfirmDelete = new ConfirmDelete();

  tooltips = tooltips;
  navfields = navfields;
  extrafields = extrafields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  privileges = privileges;
  placeholders = placeholders;

  page_section: string = 'resources';
  page_component: string = 'tools';
  page_privileges: number = 1;

  constructor(
    private formBuilder: FormBuilder,
    public resourcesService: ResourcesService
  ) {
  }

  ngOnInit(): void {
    // build form for adding another tool
    this.addToolForm = this.formBuilder.group({
      name: [this.toolModel.name, [Validators.required]],
      active: this.toolModel.active,
      specification: this.toolModel.specification,
      availability_set: this.toolModel.availability_set,
      start_time: this.toolModel.start_time,
      end_time: this.toolModel.end_time,
      week_days: this.toolModel.week_days,
      area: this.toolModel.area,
    });    

    this.session.refresh();
    if (!this.session.canEdit()) { this.disabled = true; }
    this.getAllTools();

    // disable clicking refresh right away (prompt 04, cluster C)
    this.refreshGuard.lock();
  }

  getAllTools() {
    this.resourcesService.getTools(false).subscribe(
      (res) => {
        this.api_response = true;
        this.tools = res || [];
        this.buildForms();
        this.limitTimeInput();
      },
      err => {
        this.api_response = true;
        this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
      }
    );
  }

  buildForms() {
    this.editToolForms = this.tools.map((tool, i) =>
      this.formBuilder.group({
        id: tool.id,
        name: tool.name,
        active: tool.active,
        specification: tool.specification,
        availability_set: tool.availability_set,
        start_time: tool.start_time || '00:00',
        end_time: tool.end_time || '00:00',
        week_days: tool.week_days,
        area: tool.area
      })
    );

    this.week_days_checkboxes = this.tools.map(() => Array(7).fill(false));
    this.buildCheckboxes();
  }

  getProperty(formControlName: string, index: number) {
    const control = this.editToolForms[index].get(formControlName);
    if (control) {
      return control.value;    
    }
  }

  active(i: number) { return this.getProperty('active',i); }
  availability_set(i: number) { return this.getProperty('availability_set',i); }
  name(i: number) { return this.getProperty('name',i); }
  tool_id(i: number) { return this.getProperty('id',i); }  
  area(i: number) { return this.getProperty('area',i); }
  specification(i: number) { return this.getProperty('specification',i); }    

  toggleProperty(formControlName: string, index: number) {
    const control = this.editToolForms[index].get(formControlName);
    if (control) {
      control.setValue(!control.value);
      control.markAsTouched();
    }
  }

  toggle_active(i: number) { this.toggleProperty('active', i); }
  toggle_availability_set(i: number) { this.toggleProperty('availability_set', i); }  

  addToolFormSubmit() {

    // do not allow adding tools beyond 53 in total
    if (this.tools.length >= 53) {
      this.notify.fail(apiresponses.save_fail);
      return
    };    

    if(!this.addToolForm?.valid) return;

    this.addToolFormSubmitExec(this.addToolForm?.getRawValue());
  }

  addToolFormSubmitExec(formData: FormPayload) {
    this.resourcesService.createTool(formData).subscribe(
      (res) => {
        this.notify.success(apiresponses.save_success);
        this.tools = res;
        this.buildForms();
        this.addToolForm?.reset();
      },
      err => {
        this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
      }
    );
  }

  refresh() {
    this.refreshGuard.lock();
    this.saving = true;
    setTimeout(() => { this.saving = false; }, 5000);
    this.getAllTools();
  }

  CustomAvailability(index: number) {
    this.customization_object = index;
    this.customization = true;
  }

  stopCustomization(): void {
    this.customization = false;
    this.customization_object = -1;
  }

  limitTimeInput() {

    if(!this.customization) { return }
    
    let start_time = this.editToolForms[this.customization_object].controls['start_time'].value;
    let end_time = this.editToolForms[this.customization_object].controls['end_time'].value;

    [start_time, end_time] = this.resourcesService.limitTimeInputStartEnd(start_time, end_time);

    setTimeout(() => {
      this.editToolForms[this.customization_object].controls['start_time'].setValue(start_time);
      this.editToolForms[this.customization_object].controls['end_time'].setValue(end_time);
    }, 1000);
  }

  buildCheckboxes() {
    this.week_days_checkboxes = this.tools.map((tool, i) => {
      let boolArray = intToBoolArray(tool.week_days).reverse();
      return Array(7).fill(false).map((_, j) => j < boolArray.length ? boolArray[j] : false);
    });
  }

  editToolFormsSubmit() {

    this.saving = true;

    let formData = [];

    // convert boolean form inputs into integer; set week_day
    let boolArray: boolean[] = [];
    let week_days_int: number = 0;
    for (let i = 0; i < this.editToolForms.length; i++) {

      let form = this.editToolForms[i].getRawValue();

      boolArray = [];

      for (let j = 0; j < this.week_days_checkboxes[i].length; j++) {
        boolArray.push(this.week_days_checkboxes[i][j]);
      }

      week_days_int = boolArrayToInt(boolArray.reverse());
      // `0` means "never available" and the backend refuses it (`serializers.py`
      // validate_week_days: "leave it null for every day!"). A tool that shipped
      // `week_days: null` (no weekday restriction) must keep that meaning when no
      // day chip is toggled - the form always submits an integer, so without this
      // guard saving ANY null-week_days tool (the e2e fixture's TOOLA/TOOLB ship
      // null) is impossible. Found by the prompt-12 live suite on
      // /facilities/equipment/.
      form['week_days'] =
        week_days_int === 0 && this.tools[i].week_days === null ? null : week_days_int;

      formData.push(form); 
    }

    this.editToolFormsSubmitExec(formData);
  }  

  editToolFormsSubmitExec(formData: FormPayload[]) {
    this.resourcesService.editTools(formData).subscribe(
      (res) => {
        this.notify.success(apiresponses.save_success);
        setTimeout(() => { this.saving = false; }, 3000);
        this.tools = res;
        this.buildForms();
      },
      err => {
        this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        setTimeout(() => { this.saving = false; }, 5000);
      }
    );
  }

  toggleHideInactive() { this.hide_inactive = !this.hide_inactive }

  deleteToolFormSubmit(index: number) {
    this.confirm_delete.confirm = false;
    this.saving = true;

    const id = this.tool_id(index);
    const form = { 'tool_id': id };

    this.resourcesService.deleteTool(form).subscribe(
      (res) => {
        this.notify.success(apiresponses.save_success);
        setTimeout(() => { this.saving = false; }, 3000);
        this.customization = false;
        this.tools = res;
        this.buildForms();
      },
      err => {
        this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        setTimeout(() => { this.saving = false; }, 5000);
      }
    );
  }

  checkDelete(index: number) {
    return !(this.confirm_delete.id === index && this.confirm_delete.confirm);
  }

  askConfirmDelete(index: number) {
    setTimeout(() => {
      this.confirm_delete.id = index;
      this.confirm_delete.confirm = true;
      setTimeout(() => { this.confirm_delete.id = -1; this.confirm_delete.confirm = false; }, 10000);
    }, 1000);
  }
}