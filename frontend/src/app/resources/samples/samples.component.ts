import { Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { environment } from '../../app.environment';
import { ResourcesService } from '../resources.service';
import { navfields, privileges, apiresponses, buttonfields } from '../resources.enums'
import { FormBuilder, ReactiveFormsModule, FormGroup, Validators } from '@angular/forms';
import { SampleType } from '../models/sampletype.model'
import { tooltips, extrafields, placeholders } from './samples.enums'
import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { RouterLink } from '@angular/router';
import { PageHeaderComponent } from '../../shared/page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-samples',
    imports: [TooltipDirective, FontAwesomeModule, RouterLink, ReactiveFormsModule, PageHeaderComponent, NotificationDirective],
    templateUrl: './samples.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './samples.component.css'
})
export class SamplesComponent implements OnInit {

  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';
  type: string = '';

  disabled: boolean = false;

  navfields = navfields;
  privileges = privileges;

  sampleTypes: SampleType[]; // for receiving django objects
  sampleTypeModel: SampleType;
  addSampleTypeForm: FormGroup | null = null; // for adding another sample type
  editSampleTypeForms: FormGroup[] = []; // for editing all sample types

  read_success: boolean = true;
  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  enable_refresh: boolean = false;
  error: string = '';
  api_response: boolean = false;
  edit_mode: boolean = false;
  edit_index: number = -1;

  apiresponses = apiresponses;
  buttonfields = buttonfields;
  tooltips = tooltips;
  extrafields = extrafields;
  placeholders = placeholders;

  page_section: string = 'resources';
  page_component: string = 'materials';
  page_privileges: number = 1;

  constructor(
    private formBuilder: FormBuilder,
    private resourcesService: ResourcesService,
    public library: FaIconLibrary, 
  ) {
    library.addIconPacks(fas);
    this.sampleTypes = [];    
    this.sampleTypeModel = new SampleType();
  }

  ngOnInit(): void {
    this.getGlobals();

    // build form for adding another type
    this.addSampleTypeForm = this.formBuilder.group({
      name: [this.sampleTypeModel.name, [Validators.required]],
      unit: this.sampleTypeModel.unit,
      specification: this.sampleTypeModel.specification,
      active: this.sampleTypeModel.active,
    });

    this.getAllSampleTypes();

    // disable clicking refresh right away
    setTimeout(() => { this.enable_refresh = true; }, 5000);    
  }

  getGlobals() {
    [this.locale, this.timezone, this.type] = this.resourcesService.getGlobals();

    if (this.type != environment.COOKIE_VALUE_STAFF && this.type != environment.COOKIE_VALUE_ADMIN) {
      this.disabled = true;
    }
  }

  getAllSampleTypes() {
    this.resourcesService.getSampleTypes(false).subscribe(

      {
        next: (res: any) => {
          this.api_response = true;
          this.sampleTypes = res

          // have to build forms by calling function because of subscribe delay
          this.buildForms()
        },
        error: (err) => {
          this.api_response = true;
          this.error = describeApiError(err, apiresponses.noresponse);
          this.read_success = false;
          setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
        },
      }
    );
  }

  buildForms() {

    this.editSampleTypeForms = this.sampleTypes.map((sampletype: SampleType) =>
      this.formBuilder.group({
        id: sampletype.id,
        name: [sampletype.name, [Validators.required]],
        unit: sampletype.unit,
        specification: sampletype.specification,
        active: sampletype.active,        
      })
    );

  }

  getProperty(formControlName: string, index: number) {
    const control = this.editSampleTypeForms[index].get(formControlName);
    if (control) {
      return control.value;    
    }
  }

  active(i: number) { return this.getProperty('active',i); }
  get_id(i: number) { return this.getProperty('id',i); }  
  get_name(i: number) { return this.getProperty('name',i); } 
  get_unit(i: number) { return this.getProperty('unit',i); } 
  get_specification(i: number) { return this.getProperty('specification',i); }       

  toggle_active(i: number) {
    const control = this.editSampleTypeForms[i].get('active');
    control?.setValue(!control.value);
    control?.markAsTouched();       
  }

  addSampleTypeFormSubmit() {

    if(!this.addSampleTypeForm?.valid) return;

    // cannot be done in ngOnInit since this.groups may not yet be available
    var no_sampletypes = this.sampleTypes.length;

    // do not allow adding sample type beyond 1023 in total
    if (no_sampletypes >= 1023) {
      this.save_fail = true;
      setTimeout(() => { this.save_fail = false; }, 5000);
      return
    };

    const formData = this.addSampleTypeForm?.getRawValue();

    this.resourcesService.createSampleType(formData).subscribe(

      {
        next: (res: any) => {
          this.save_success = true;
          setTimeout(() => { this.save_success = false; }, 5000);

          this.sampleTypes = res;
          this.buildForms();

          this.addSampleTypeForm?.reset();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  editSampleTypeFormsSubmit() {

    this.saving = true;

    var formData = [] as any[];

    // get data from forms
    for (let editSampleTypeForm of this.editSampleTypeForms) {
      formData.push(editSampleTypeForm.getRawValue());
    };

    this.resourcesService.editSampleTypes(formData).subscribe(

      {
        next: (res: any) => {
          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);

          this.sampleTypes = res;
          this.buildForms();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }


  deleteSampleTypeFormSubmit(index: number) {

    this.saving = true;

    let form = { 'sampletype_id': this.get_id(index) };

    this.resourcesService.deleteSampleType(form).subscribe(

      {
        next: (res: any) => {
          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);
          this.edit_mode = false;

          this.sampleTypes = res;
          this.buildForms();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  refresh() {
    this.api_response = false;
    this.enable_refresh = false;
    this.saving = true;
    setTimeout(() => { this.enable_refresh = true; this.saving = false; }, 5000);

    this.sampleTypes = [];

    this.getAllSampleTypes();
  }  

  edit(i: number) {
    this.edit_mode = true;
    this.edit_index = i;
  }

}
