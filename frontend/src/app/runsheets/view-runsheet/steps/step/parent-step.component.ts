import { Component, OnInit, Input, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder,ReactiveFormsModule, FormGroup } from '@angular/forms';
import { RunsheetsService } from '../../../runsheets.service';
import { Step } from '../../../models/step.model'
import { Group } from '../../../models/group.model'
import { apiresponses, buttonfields } from '../../../runsheets.enums'
import { groupOptions, tooltips, extrafields, placeholders } from '../steps.enums'
import { LinkyModule } from 'ngx-linky';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { CustomSetting } from '../../../models/custom_setting.model'
import { Subscription } from 'rxjs';

//import { RevoGrid } from "@revolist/angular-datagrid";

/*
const cellTemplate = (createElement: any, elem: any) => {
  const newDiv = createElement('div', { style: { marginLeft: `${elem.model.level * 20}px` }}, elem.value)
  return newDiv;
};
*/

@Component({
    selector: 'app-parent-step',
    imports: [ReactiveFormsModule, LinkyModule, FontAwesomeModule],
    templateUrl: './empty.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: '../steps.component.css'
})
export class ParentStepComponent implements OnInit, OnDestroy {

  @Input() headerId: number = 0;
  @Input() edit_mode: boolean = false; 
  @Input() state: number = 0; // draft, active etc.   
  @Input() locale = 'en-GB';
  @Input() timezone = 'Europe/Amsterdam';  
  @Input() step: Step = new Step(); 
  @Input() steps: Step[] = [];
  @Input() groups: Group[] = [];
  
  /*
  grid_columns = [
    {
      prop: "name",
      name: navfields.categories,
      readonly: true,      
      size: 300,
      cellTemplate: cellTemplate,
    },
    {
      prop: "recipes",
      name: navfields.recipes,
      readonly: true,
      size: 300,          
    },
    {
      prop: "tools",      
      name: navfields.tools,
      readonly: true,
      size: 300,   
    },
    {
      prop: "operators",      
      name: navfields.operators,
      readonly: true,
      size: 300,   
    },        
  ];
  */
  
  groupsSubscription: Subscription = new Subscription();; // get changes to groups

  editStepForm: FormGroup | null = null;  
  stepModel: Step = new Step(); // for adding another step
  time_delta_options: string[] = [];
  groupCheckboxes: boolean[] = []; // stores state of checkboxes for each step
  groupSelectCustom: boolean = false; // turn custom group selection on or off
  custom_settings: any[] = []; // for storing all custom settings in non-json format until submit  
  editCustomDummyForms: FormGroup[] = []; // for editing custom settings in non-json format until submit
  customSettingModels: CustomSetting[];

  tooltips = tooltips;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  extrafields = extrafields;
  placeholders = placeholders
  groupOptions = groupOptions;  

  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  error: string = '';

  constructor(
    public formBuilder: FormBuilder,
    public runsheetsService: RunsheetsService,
    public library: FaIconLibrary,    
  ) {
    library.addIconPacks(fas); 

    this.customSettingModels = new Array<CustomSetting>();
    for (let i = 0; i < 7; i++) this.customSettingModels.push(new CustomSetting());

    for (let i = 0; i < 24; i++) {
      const hour = i.toString().padStart(2, '0');
      this.time_delta_options.push(`${hour}:00`, `${hour}:15`, `${hour}:30`, `${hour}:45`);
    };
  }

  ngOnInit(): void {
    this.buildForm();

    this.groupsSubscription = this.runsheetsService.onGroupsChange.subscribe((groups: Group[]) => {

      let length_old_groups = this.groups.length;

      this.groups = groups;

      // remove group selection in all unfinished steps in case of group deletion
      if (this.groups.length < length_old_groups) {

        if (this.step.groups && !this.step.operator_stop.length) {
          this.step.selection_method = 0;
          this.step.selected_groups = 0;

          this.editStepForm?.patchValue({
            selection_method: 0,
            selected_groups: 0,
          })
        }

        this.groupSelectCustom = false;
        this.buildCheckboxes();
      }

    });    
  }

  ngOnDestroy(): void {
    this.groupsSubscription?.unsubscribe();  
  }

  buildForm() {

    this.setGroupSelectionMode();

    // convert JSON if not already converted for groups of stopped step
    if (this.step.operator_stop.length && this.step.stop_groups != null && typeof(this.step.stop_groups) === 'string') {
      this.step.stop_groups = JSON.parse(this.step.stop_groups)
    } 

    const _time_delta = `${this.step.time_delta.split(':')[0]}:${this.step.time_delta.split(':')[1]}`;

    this.editStepForm = this.formBuilder.group({
      id: this.step.id,
      header_id: this.step.header_id,
      process_category: this.step.process_category,
      process_recipe: this.step.process_recipe,
      selection_method: this.step.selection_method,
      selected_groups: this.step.selected_groups,
      tool: this.step.tool,
      tool_needed: this.step.tool_needed,
      operator: this.step.operator,
      operator_needed: this.step.operator_needed,
      start: this.step.start, // no conversion from UTC needed as it is read-only
      stop: this.step.stop, // no conversion from UTC needed as it is read-only
      operator_start: this.step.operator_start,
      operator_stop: this.step.operator_stop,
      groups: this.step.groups,
      notes: '', // use form input for add note functionality
      time_fixed: this.step.time_fixed,
      time_per_batch: this.step.time_per_batch,
      time: this.step.time,
      time_delta: _time_delta,
      time_delta_sign: this.step.time_delta_sign,
      batch_size: this.step.batch_size,
      customization: this.step.customization,
      customization_needed: this.step.customization_needed,
      custom_settings: this.step.custom_settings,
      same_day_needed: this.step.same_day_needed,
      dependency: this.step.dependency,
      dependency_needed: this.step.dependency_needed,
      chain: this.step.chain,
      chain_needed: this.step.chain_needed,
      move_up: 1,
      move_down: 1,
      protocol: this.step.protocol,
    })

    // parse JSON custom_settings and store in custom_settings_list
    if (this.step.custom_settings) { this.custom_settings = JSON.parse(this.step.custom_settings) }
    else { this.custom_settings = []; }

    // build dummy form for editing customizable parameters of current recipe
    this.editCustomDummyForms = this.custom_settings.map((setting, index) => (
      this.formBuilder.group({
        value: setting.value,
        [`active${index}`]: setting.active
      })
    ));

    this.buildCheckboxes();
  }

  buildCheckboxes() {
    // add checkboxes to steps and set correct state
    const boolArray = this.runsheetsService.intToBoolArray(this.step.selected_groups).reverse();
    this.groupCheckboxes = this.groups.map((_, index) => (
      boolArray[index] || false
    ));
  }

  setGroupSelectionMode() { // set state of custom group selection
    switch (this.step.selection_method) {
      case 4:
      case 5:
        this.groupSelectCustom = true;
        break;
      default:
        this.groupSelectCustom = false;
        break;
    }
  }  

}
