import { Component, OnInit, OnDestroy, Input, Output, EventEmitter, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder } from '@angular/forms';
import { RunsheetsService } from '../../runsheets.service';
import { Step, ConfirmStop, ConfirmDelete, ShowAddNoteInput, ShowCustomSettings, ShowEditProtocol } from '../../models/step.model'
import { Subscription } from 'rxjs';
import { apiresponses, buttonfields } from '../../runsheets.enums'
import { tooltips, extrafields, placeholders } from './steps.enums'
import { TooltipDirective } from '../../../ui/tooltip.directive';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { NotificationDirective } from '../../../ui/notification.directive';
import { StepComponent } from './step/step.component';
import { NotesComponent } from './notes/notes.component';
import { describeApiError } from '../../../shared/api-error';

@Component({
    selector: 'app-steps',
    imports: [
        TooltipDirective,
        FontAwesomeModule,
        NotificationDirective,
        StepComponent,
        NotesComponent
    ],
    templateUrl: './steps.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './steps.component.css'
})
export class StepsComponent implements OnInit, OnDestroy {
  @Input() headerId: number = 0;
  @Input() stepsView: Step[] = [];
  @Input() categoriesView: any[] = [];
  @Input() recipesView: any[] = [];
  @Input() groupsView: any[] = [];
  @Input() api_response: boolean = false;
  @Input() state: number = 0; // draft, active etc.
  @Input() locale = 'en-GB';
  @Input() timezone = 'Europe/Amsterdam';
  @Output() steps_csv = new EventEmitter<string>(); // for exporting CSV data

  step_csv_list: string[] = []; // for storing CSV from individual steps
  public steps: Step[] = [];
  public categories: any;
  public notes: any[] = [];
  public recipes: any;
  public groups: any[] = [];
  edit_mode_step: boolean[] = []; // for toggling edit mode of individual steps

  branches_selection: any[] = []; // selection of categories that user sees
  add_disable: boolean = true;
  selected_category: any = {};
  recipes_selection: any[] = [];
  selected_recipe: any = {};
  matrix_mode: boolean = false;  

  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  error: string = '';

  csvExportSubscription: Subscription = new Subscription();
  stepsSubscription: Subscription = new Subscription();
  dummyStepComponent: StepComponent;

  tooltips = tooltips;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  extrafields = extrafields;
  placeholders = placeholders;

  confirm_stop: ConfirmStop = new ConfirmStop();
  confirm_delete: ConfirmDelete = new ConfirmDelete();
  show_add_note: ShowAddNoteInput = new ShowAddNoteInput();
  show_custom_settings: ShowCustomSettings = new ShowCustomSettings();
  show_edit_protocol: ShowEditProtocol = new ShowEditProtocol();  

  constructor(
    private formBuilder: FormBuilder,
    private runsheetsService: RunsheetsService,
    public library: FaIconLibrary,    
  ) {
    library.addIconPacks(fas);
    this.dummyStepComponent = new StepComponent(this.formBuilder, this.runsheetsService, this.library);
  }

  ngOnInit(): void {
    this.copy_steps_data();

    this.stepsSubscription = this.runsheetsService.onStepsChange.subscribe((steps: Step[]) => {
      this.edit_mode_step = this.edit_mode_step.map(() => false);
      this.steps = [...steps];
    });

    this.csvExportSubscription = this.runsheetsService.onCSVExport.subscribe(() => {
      this.generateStepsCSV();
    });
  }

  ngOnDestroy(): void {  
    this.stepsSubscription?.unsubscribe();    
    this.csvExportSubscription?.unsubscribe();
  }

  // Use StepComponent for printing functions
  printTimeDelta(sign: boolean, duration: string): string {
    return this.dummyStepComponent.printTimeDelta(sign, duration);
  }

  printGroupSelection(input: [Step, any[]]): string { // step and groups as input
    return this.dummyStepComponent.printGroupSelection(input);
  }

  printEmpty(input: string): string {
    return this.dummyStepComponent.printEmpty(input);
  }

  calcSize(input: [Step, any[]]): number { // step and groups as input
    return this.dummyStepComponent.calcSize(input);  
  }

  calcTime(input: [Step, any[]]): string { // step and groups as input
    return this.dummyStepComponent.calcTime(input);    
  }

  printTimeNeeded(duration: string): string {
    return this.dummyStepComponent.printTimeNeeded(duration);     
  }

  printStartStop(startstop: string): string {
    return this.dummyStepComponent.printStartStop(startstop);
  }

  generateStepsCSV(): void {

    const separator: string = "\t";
    let csvContent =

      tooltips.step + separator +
      tooltips.category + separator +
      tooltips.recipe + separator +
      tooltips.same_day + separator +
      tooltips.tool + separator +
      tooltips.operator + separator +
      tooltips.dependency + separator +
      tooltips.chain + separator +
      tooltips.time_delta + separator +
      tooltips.groups + separator +
      tooltips.size + separator +
      tooltips.time + separator +
      tooltips.start + separator +
      tooltips.stop + separator +
      extrafields.notes + separator +
      extrafields.parameters + separator + '\n'

    for (var i: number = 0; i < this.steps.length; i++) {
      const step = this.steps[i];
      const tool = step.tool ? step.tool && step.tool_needed : '-';
      const operator = step.operator ? step.operator && step.operator_needed : '-';
      const dependency = step.dependency ? step.dependency && step.dependency_needed : '-';
      const chain = step.chain ? step.chain && step.chain_needed : '-';
      const time = step.operator ? this.printTimeDelta(step.time_delta_sign, step.time_delta) : '-';
      const size = step.groups ? this.calcSize([step,this.groups]) : '-';
      const start = step.operator_start.length ? this.printStartStop(step.start) : '-';
      const stop = step.operator_stop.length ? this.printStartStop(step.stop) : '-';

      let notes = '';

      if (step.notes) {

        let _notes = JSON.parse(step.notes)

        for (var j: number = 0; j < _notes.length; j++) {
          notes = notes.concat(_notes[j].name + ': ' + _notes[j].text + '; ')
        }
      }

      if(!notes.length) { notes = '-' }      

      let custom_settings = '';

      if (step.customization && step.customization_needed) {
        
        let _custom_settings = [];
        if (step.custom_settings) { _custom_settings = JSON.parse(step.custom_settings) }

        for (var j: number = 0; j < _custom_settings.length; j++) {
          if (_custom_settings[j].active) {
            let param: string = _custom_settings[j].parameter;
            let value: string = _custom_settings[j].value;
            let unit: string = _custom_settings[j].unit;
            custom_settings = custom_settings.concat(param + ': ' + value + ' ' + unit + '; ')
          }
        }
      }

      if(!custom_settings.length) { custom_settings = '-' }

      const csv_string: string = i + separator +
        this.printEmpty(step.process_category) + separator +
        this.printEmpty(step.process_recipe) + separator +
        step.same_day_needed + separator +
        tool + separator +
        operator + separator +
        dependency + separator +
        chain + separator +
        time + separator +
        this.printGroupSelection([step,this.groups]) + separator +
        size + separator +
        this.printTimeNeeded(this.calcTime([step,this.groups])) + separator +
        start + separator +
        stop + separator +
        notes + separator +
        custom_settings + separator +
        '\n';
      csvContent = csvContent.concat(csv_string);
    }

    this.steps_csv.emit(csvContent);

  }  

  copy_steps_data(): void {

    if (!this.api_response) {
      setTimeout(() => { this.copy_steps_data(); }, 100);
      return;
    }

    this.steps = [...this.stepsView];
    this.categories = [...this.categoriesView];
    this.recipes = [...this.recipesView];
    this.groups = [...this.groupsView];

    // initialize storage variables that affect individual steps
    this.steps.forEach((step: any) => {this.edit_mode_step.push(false); this.step_csv_list.push('');})

    this.resetTree();

  }

  processCategorySelection(event: Event): void {
    const selected_index = (event.target as HTMLSelectElement).selectedIndex - 1;
    const selected_id = this.branches_selection[selected_index].id
    
    // if selected item has subitems then generate new selection list
    let has_subcategories = false;
    let branches_selection_copy = [];

    for (const branch of this.categories) {
      if (branch.parent_id === selected_id && branch.active) {
        has_subcategories = true;
        let item = { "name": branch.name, "id": branch.id, "tool": branch.tool, "operator": branch.operator, "groups": branch.groups };
        branches_selection_copy.push(item);
      }
    }

    // set selected category before re-assigning branches, in case recipe is in parent category
    this.selected_category = this.branches_selection[selected_index];

    if (has_subcategories) {
      this.branches_selection = branches_selection_copy;
    }

    let recipes_selection_copy = [];

    for (const recipe of this.recipes) {
      if (recipe.category_id === selected_id && recipe.active) {
        let item = {
          "id": recipe.id, "name": recipe.name
        };
        recipes_selection_copy.push(item);
      }
    }

    this.recipes_selection = recipes_selection_copy;

  }

  processRecipeSelection(event: Event): void {
    var selected_index = (event.target as HTMLSelectElement).selectedIndex - 1;
    this.selected_recipe = this.recipes_selection[selected_index];
    this.add_disable = false;
  }

  resetTree(): void {
    this.add_disable = true;
    this.branches_selection = [];
    this.recipes_selection = [];

    for (const branch of this.categories) {

      // find root by adding branches without parent
      if (branch.parent_id === null && branch.active) {
        const item = { "name": branch.name, "id": branch.id, "tool": branch.tool, "operator": branch.operator, "groups": branch.groups };
        this.branches_selection.push(item);
      }
    }
  }

  addStepFormSubmit(): void {

    // do not allow adding steps beyond 128 in total
    if (this.steps.length >= 128) {
      this.save_fail = true;
      this.error = extrafields.maxsteps;
      setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
      return
    };

    this.saving = true;

    this.runsheetsService.addStep({'header_id':this.headerId,'selected_recipe_id':this.selected_recipe.id}).subscribe(
      {
        next: (res) => {          
          this.save_success = true;
          setTimeout(() => { this.save_success = false;  this.saving = false; }, 3000);

          this.steps = Object.values(res);
        },
        error: (err) => {          
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.saving = false; }, 5000);
        },
      }
    );

  }

  checkStart(index: number): boolean {

    if (!this.steps.length || this.state !== 1) { return false; }
    if (this.steps[index].operator_start.length) { return false; }

    // if first step and not yet started
    if (!index && !this.steps[0].operator_start.length) { return true; }

    if (index > 0 && index < this.steps.length && this.steps[index - 1].operator_stop.length) { return true; }

    return false;
  }

  checkCancelStart(index: number): boolean {

    if (!this.steps.length || this.state !== 1) { return false; }

    if (!this.steps[index].operator_start.length || this.steps[index].operator_stop.length) { return false; }

    return true;
  }

  checkStop(index: number): boolean {

    if (this.confirm_stop.id === index && this.confirm_stop.confirm) { return false; }

    if (!this.steps.length || this.state !== 1) { return false; }
    
    if (this.steps[index].operator_start.length && !this.steps[index].operator_stop.length ) { return true; }

    return false;
  }

  startStep(index: number): void {
    if (!this.steps.length || this.steps[index].operator_start.length) { return; }

    let stepId = this.steps[index].id;

    this.runsheetsService.startstopStep(stepId).subscribe(
      res => this.steps = Object.values(res)
    );
  }

  cancelStartStep(index: number): void {
    if (!this.steps.length || !this.steps[index].operator_start.length) { return; }

    let stepId = this.steps[index].id;

    this.steps[index].operator_stop = '';

    this.runsheetsService.cancelStartStep(stepId).subscribe(
      res => {
          this.steps = Object.values(res);
          this.confirm_stop.id = -1;
          this.confirm_stop.confirm = false;
      }
    );
  }  

  askConfirmStop(index: number): void {
    this.confirm_stop.id = index;
    this.confirm_stop.confirm = true;

    setTimeout(() => { this.confirm_stop.id = -1; this.confirm_stop.confirm = false; }, 10000);
  }

  stopStep(index: number): void {
    if (!this.steps.length || this.steps[index].operator_stop.length) { return; }

    let stepId = this.steps[index].id;

    this.confirm_stop.id = -1;
    this.confirm_stop.confirm = false;

    this.runsheetsService.startstopStep(stepId).subscribe(
      res => this.steps = Object.values(res)
    );
  }

  openNoteInput(index: number): void {

    if (this.show_add_note.id === index && this.show_add_note.show) { this.closeNoteInput(); return; }

    this.show_add_note.id = index;
    this.show_add_note.show = true;
  }

  closeNoteInput(): void {
    this.show_add_note.id = -1;
    this.show_add_note.show = false;
  }

  checkDelete(index: number): boolean {
    if (this.confirm_delete.id == index && this.confirm_delete.confirm) { return false; }
    return true;
  }

  askConfirmDelete(index: number): void {
    this.confirm_delete.id = index;
    this.confirm_delete.confirm = true;

    setTimeout(() => { this.confirm_delete.id = -1; this.confirm_delete.confirm = false; }, 10000);
  }

  deleteStep(index: number): void {

    let stepId = this.steps[index].id;

    this.confirm_delete.id = -1;
    this.confirm_delete.confirm = false;

    this.runsheetsService.deleteStep(stepId).subscribe(

      {
        next: (res) => {
          this.save_success = true;
          setTimeout(() => { this.save_success = false; }, 3000);

          this.steps = Object.values(res);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }

    );
  }

  // set edit mode of individual steps
  set_edit_mode_step(index?: number): void {
    this.edit_mode_step = this.edit_mode_step.map(_ => false);

    if(typeof index !== 'undefined') {this.edit_mode_step[index] = true;}
  }

  // store CSV strings from each individual step
  setStepCSV(event: string, index: number): void { this.step_csv_list[index] = event; }

  toggle_matrix_mode(): void {
    this.matrix_mode = !this.matrix_mode;
  }
}

