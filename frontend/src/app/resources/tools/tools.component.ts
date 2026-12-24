import { Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, FormGroup, Validators } from '@angular/forms';
import { ResourcesService } from '../resources.service';
import { Tool, ConfirmDelete } from '../models/tool.model';
import { environment } from '../../app.environment';
import { navfields, apiresponses, buttonfields, privileges, days, days_s } from '../resources.enums';
import { tooltips, extrafields, placeholders } from './tools.enums';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { RouterLink } from '@angular/router';
import { NgClass } from '@angular/common';
import { PageHeaderComponent } from '../../shared/page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-tools',
    imports: [
        TooltipDirective, FontAwesomeModule, RouterLink, NgClass, ReactiveFormsModule,
        PageHeaderComponent, NotificationDirective
    ],
    templateUrl: './tools.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './tools.component.css'
})
export class ToolsComponent implements OnInit {
  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';
  type: string = '';

  tools: Tool[] = [];
  toolModel: Tool = new Tool();
  addToolForm: FormGroup | null = null;
  editToolForms: FormGroup[] = [];

  read_success: boolean = true;
  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  dorefresh: boolean = false;
  enable_refresh: boolean = false;

  customization: boolean = false; // enter customization interface
  customization_object: number = -1; // object to add customization to

  day_names: string[] = Object.values(days_s);
  day_names_full: string[] = Object.values(days);
  week_days_checkboxes: boolean[][] = [];

  error: string = '';
  disabled: boolean = false;
  hide_inactive: boolean = false;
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
    public resourcesService: ResourcesService,
    private library: FaIconLibrary
  ) {
    this.library.addIconPacks(fas);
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

    this.getGlobals();
    this.getAllTools();

    // disable clicking refresh right away
    setTimeout(() => { this.enable_refresh = true; }, 5000);
  }

  getGlobals() {
    [this.locale, this.timezone, this.type] = this.resourcesService.getGlobals();

    if (this.type !== environment.COOKIE_VALUE_STAFF && this.type !== environment.COOKIE_VALUE_ADMIN) {
      this.disabled = true;
    }
  }

  getAllTools() {
    this.resourcesService.getTools(false).subscribe(
      (res: any) => {
        this.tools = res || [];
        this.buildForms();
        this.limitTimeInput();
      },
      err => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.read_success = false;
        setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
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
      this.save_fail = true;
      setTimeout(() => { this.save_fail = false; }, 5000);
      return
    };    

    if(!this.addToolForm?.valid) return;

    this.addToolFormSubmitExec(this.addToolForm?.getRawValue());
  }

  addToolFormSubmitExec(formData: any) {
    this.resourcesService.createTool(formData).subscribe(
      (res: any) => {
        this.save_success = true;
        setTimeout(() => { this.save_success = false; }, 5000);
        this.tools = res;
        this.buildForms();
        this.addToolForm?.reset();
      },
      err => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.save_fail = true;
        setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
      }
    );
  }

  refresh() {
    this.enable_refresh = false;
    this.saving = true;
    setTimeout(() => { this.enable_refresh = true; this.saving = false; }, 5000);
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
      let boolArray = this.resourcesService.intToBoolArray(tool.week_days).reverse();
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

      week_days_int = this.resourcesService.boolArrayToInt(boolArray.reverse());
      form['week_days'] = week_days_int;

      formData.push(form); 
    }

    this.editToolFormsSubmitExec(formData);
  }  

  editToolFormsSubmitExec(formData: any) {
    this.resourcesService.editTools(formData).subscribe(
      (res: any) => {
        this.save_success = true;
        setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);
        this.tools = res;
        this.buildForms();
      },
      err => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.save_fail = true;
        setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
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
      (res: any) => {
        this.save_success = true;
        setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);
        this.customization = false;
        this.tools = res;
        this.buildForms();
      },
      err => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.save_fail = true;
        setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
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