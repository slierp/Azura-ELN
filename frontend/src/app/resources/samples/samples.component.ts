import { inject, Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { ResourcesService } from '../resources.service';
import { navfields, privileges, apiresponses, buttonfields } from '../resources.enums'
import { FormBuilder, ReactiveFormsModule, FormGroup, Validators } from '@angular/forms';
import { SampleType } from '../models/sampletype.model'
import { tooltips, extrafields, placeholders } from './samples.enums'
import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RouterLink } from '@angular/router';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { EmptyStateComponent } from '../../layout/empty-state/empty-state.component';
import { SkeletonTableComponent } from '../../layout/skeleton-table/skeleton-table.component';
import { NotificationService } from '../../core/notification.service';
import { RefreshGuardService } from '../../core/refresh-guard.service';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-samples',
    imports: [TooltipDirective, FontAwesomeModule, RouterLink, ReactiveFormsModule, PageShellComponent, EmptyStateComponent, SkeletonTableComponent],
    providers: [RefreshGuardService],
    templateUrl: './samples.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './samples.component.css'
})
export class SamplesComponent implements OnInit {

  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);
  // CRUD feedback + refresh cooldown come from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);
  public readonly refreshGuard = inject(RefreshGuardService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  disabled: boolean = false;

  navfields = navfields;
  privileges = privileges;

  sampleTypes: SampleType[]; // for receiving django objects
  sampleTypeModel: SampleType;
  addSampleTypeForm: FormGroup | null = null; // for adding another sample type
  editSampleTypeForms: FormGroup[] = []; // for editing all sample types

  // `saving` drives the save-button spinner and `api_response` gates the table
  // render; the CRUD feedback flags (read_success/save_success/save_fail) and
  // the refresh cooldown moved to the cluster C services (prompt 04).
  saving: boolean = false;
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
  ) {
    this.sampleTypes = [];    
    this.sampleTypeModel = new SampleType();
  }

  ngOnInit(): void {
    this.session.refresh();
    if (!this.session.canEdit()) { this.disabled = true; }

    // build form for adding another type
    this.addSampleTypeForm = this.formBuilder.group({
      name: [this.sampleTypeModel.name, [Validators.required]],
      unit: this.sampleTypeModel.unit,
      specification: this.sampleTypeModel.specification,
      active: this.sampleTypeModel.active,
    });

    this.getAllSampleTypes();

    // disable clicking refresh right away (prompt 04, cluster C)
    this.refreshGuard.lock();
  }

  getAllSampleTypes() {
    this.resourcesService.getSampleTypes(false).subscribe(

      {
        next: (res) => {
          this.api_response = true;
          this.sampleTypes = res

          // have to build forms by calling function because of subscribe delay
          this.buildForms()
        },
        error: (err) => {
          this.api_response = true;
          this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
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
      this.notify.fail(apiresponses.save_fail);
      return
    };

    const formData = this.addSampleTypeForm?.getRawValue();

    this.resourcesService.createSampleType(formData).subscribe(

      {
        next: (res) => {
          this.notify.success(apiresponses.save_success);

          this.sampleTypes = res;
          this.buildForms();

          this.addSampleTypeForm?.reset();
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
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
        next: (res) => {
          this.notify.success(apiresponses.save_success);
          setTimeout(() => { this.saving = false; }, 3000);

          this.sampleTypes = res;
          this.buildForms();
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          setTimeout(() => { this.saving = false; }, 5000);
        },
      }
    );

  }


  deleteSampleTypeFormSubmit(index: number) {

    this.saving = true;

    let form = { 'sampletype_id': this.get_id(index) };

    this.resourcesService.deleteSampleType(form).subscribe(

      {
        next: (res) => {
          this.notify.success(apiresponses.save_success);
          setTimeout(() => { this.saving = false; }, 3000);
          this.edit_mode = false;

          this.sampleTypes = res;
          this.buildForms();
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          setTimeout(() => { this.saving = false; }, 5000);
        },
      }
    );

  }

  refresh() {
    this.refreshGuard.lock();
    this.api_response = false;
    this.saving = true;
    setTimeout(() => { this.saving = false; }, 5000);

    this.sampleTypes = [];

    this.getAllSampleTypes();
  }  

  edit(i: number) {
    this.edit_mode = true;
    this.edit_index = i;
  }

}
