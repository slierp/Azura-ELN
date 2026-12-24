import { Component, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder,ReactiveFormsModule } from '@angular/forms';
import { RunsheetsService } from '../../../runsheets.service';
import { LinkyModule } from 'ngx-linky';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { ParentStepComponent } from './parent-step.component';
import { apiresponses } from '../../../../app.enums';
import { describeApiError } from '../../../../shared/api-error';

@Component({
    selector: 'app-child-edit-step',
    imports: [ReactiveFormsModule, LinkyModule, FontAwesomeModule],
    templateUrl: './empty.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: '../steps.component.css'
})
export class ChildEditStepComponent extends ParentStepComponent { // child class with editing functions only

  constructor(
    public _formBuilder: FormBuilder,
    public _runsheetsService: RunsheetsService,
    public _library: FaIconLibrary, 
  ) { super(_formBuilder,_runsheetsService,_library); }

  groupOptionSelection(event: Event): void {
    const selected_index = (event.target as HTMLSelectElement).selectedIndex - 1;

    switch (selected_index) {
      case 0: { // None
        this.groupCheckboxes.fill(false);
        this.groupSelectCustom = false;
        break;
      }
      case 1: { // All groups
        this.groupCheckboxes.fill(true);
        this.groupSelectCustom = false;
        break;
      }
      case 2: { // All odd groups
        this.groupCheckboxes.forEach((element: any, j: number) => { (j % 2) != 0 ? this.groupCheckboxes[j] = true : this.groupCheckboxes[j] = false });
        this.groupSelectCustom = false;
        break;
      }
      case 3: { // All even groups
        this.groupCheckboxes.forEach((element: any, j: number) => { (j % 2) == 0 ? this.groupCheckboxes[j] = true : this.groupCheckboxes[j] = false });
        this.groupSelectCustom = false;
        break;
      }
      case 4: // Select range
      case 5: { // Select any
        this.groupSelectCustom = true;
        break;
      }
    }
  }  
  
  setAllCheckboxes(state: boolean): void {
    this.groupCheckboxes.fill(state);
  }  
  
  getProperty(formControlName: string) {
    const control = this.editStepForm?.get(formControlName);
    if (control) {
      return control.value;    
    }
  }

  setProperty(formControlName: string, value: any): void {
    const control = this.editStepForm?.get(formControlName);
    if (control) {
      control.setValue(value);
      control.markAsTouched();
    }
  }  

  time_delta_sign() { return this.getProperty('time_delta_sign'); }
  set_time_delta_sign(state: boolean) { this.setProperty('time_delta_sign',state); }

  tool_needed() { return  this.getProperty('tool_needed'); }
  set_tool_needed(state: boolean) { this.setProperty('tool_needed',state); }

  operator_needed() { return  this.getProperty('operator_needed'); }  
  set_operator_needed(state: boolean) { this.setProperty('operator_needed',state); }

  dependency_needed() { return this.getProperty('dependency_needed'); }
  set_dependency_needed(state: boolean) {    
    if (state) {
      this.setProperty('dependency_needed',true);
      this.setProperty('chain_needed',false);      
    }
    else {
      this.setProperty('dependency_needed',false);
    }
  }

  chain_needed() { return this.getProperty('chain_needed'); }
  set_chain_needed(state: boolean) {
    if (state) {
      this.setProperty('chain_needed',true);
      this.setProperty('dependency_needed',false);          
    }
    else {
      this.setProperty('chain_needed',false);
    }
  }

  getCustomDummyProperty(formControlName: string, index: number) {
    const control = this.editCustomDummyForms[index]?.get(formControlName);
    if (control) {
      return control.value;
    }
  }

  setCustomDummyProperty(formControlName: string, index: number, value: any) {
    const control = this.editCustomDummyForms[index]?.get(formControlName);
    if (control) {
      control.setValue(value);
      control.markAsTouched();      
    }
  }

  custom_value(i: number) { return this.getCustomDummyProperty("value",i); }
  custom_active(i: number) { return this.getCustomDummyProperty(`active${i}`,i); }

  toggle_active(i: number) {
    this.setCustomDummyProperty("active",i,!this.custom_active(i));
  }

  eraseProtocol() {
    this.setProperty('protocol','');
  }

  editStepFormSubmit() {
    if (!this.editStepForm?.valid) return;

    this.saving = true;

    // add group selection to form
    let selected_groups = this.runsheetsService.boolArrayToInt([...this.groupCheckboxes].reverse()); // create copy so that reverse() does not change groupCheckboxes
    this.setProperty('selected_groups',selected_groups);

    // get data from form
    let formData = this.editStepForm?.getRawValue();
    delete formData.notes // make sure notes are not removed

    if (formData['time']) { formData['time_delta'] += ':00' }

    // get data from dummy forms for custom settings
    let custom_needed = false;

    // read entered values from dummy forms and enter into custom_settings_list
    for (let i = 0; i < this.custom_settings.length; i++) {
      this.custom_settings[i].value = this.custom_value(i);
      this.custom_settings[i].active = this.custom_active(i);

      // check whether any custom setting is active
      if (this.custom_settings[i].active) { custom_needed = true; }
    };

    if(custom_needed) { formData['custom_settings'] = JSON.stringify(this.custom_settings) }

    this.runsheetsService.editStep(formData).subscribe(

      {
        next: (res: any) => {
          if (!res) return;

          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);

          const _time_delta = res.time_delta.split(':').slice(0, 2).join(':');

          this.editStepForm?.patchValue({
            ...res,
            time_delta: _time_delta,            
            move_up: 1,
            move_down: 1,
          })

          Object.assign(this.step, res);
          this.step.time_delta = _time_delta;
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; }, 3000);
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }  

  checkMoveUp(index: number) {

    if (index == 0) return 0;

    for (let i = index - 1; i >= 0; i--) {
      if (this.steps[i].operator_stop.length) { return (index - i - 1); }
    }

    return index;
  }

  checkMoveDown(index: number) {
    return index + 1 < this.steps.length ? this.steps.length - index - 1 : 0;
  }

  moveStep(move_up: boolean) {
    const move_by = move_up ? -this.getProperty("move_up") : this.getProperty("move_down");

    this.runsheetsService.moveStep([this.step.id, move_by]).subscribe(

      {
        next: (res) => {
          this.save_success = true;

          this.runsheetsService.stepsChange(res);
          
          setTimeout(() => { this.save_success = false; }, 3000);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }

    );
  }

}
