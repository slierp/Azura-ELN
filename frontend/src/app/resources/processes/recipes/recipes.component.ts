import { Component, OnInit, OnDestroy, Input, Output, EventEmitter, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { Subscription } from 'rxjs';
import { ResourcesService } from '../../resources.service';
import { Recipe } from '../../models/recipe.model'
import { Category } from '../../models/category.model'
import { CustomSetting } from '../../models/custom_setting.model'
import { navfields, apiresponses, buttonfields, notifications } from '../../resources.enums'
import { tooltips, extrafields, placeholders } from '../processes.enums'
import { TooltipDirective } from '../../../ui/tooltip.directive';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { RouterLink } from '@angular/router';
import { NgClass } from '@angular/common';
import { NotificationDirective } from '../../../ui/notification.directive';
import { describeApiError } from '../../../shared/api-error';

@Component({
    selector: 'app-recipes',
    imports: [TooltipDirective, FontAwesomeModule, RouterLink, NgClass, ReactiveFormsModule, NotificationDirective],
    templateUrl: './recipes.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './recipes.component.css'
})
export class RecipesComponent implements OnInit, OnDestroy {
  public recipes: Recipe[]; // for receiving django objects
  public categories: Category[]; // for receiving django objects
  addRecipeForm: FormGroup | null = null; // for adding another recipe
  recipeModel: Recipe; // for adding another recipe
  editRecipeForms: FormGroup[] = []; // for editing all recipes

  read_success: boolean = true;
  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  dorefresh: boolean = false;
  enable_refresh: boolean = false;
  error: string = '';
  confirming: boolean = false;
  api_response: boolean = false;

  customization = false; // enter customization interface
  customization_recipe = 0; // recipe to add customization to
  addParameterForm: any;
  public custom_settings_list: any[] = []; // for storing all custom settings in non-json format until submit
  editCustomDummyForms = [] as any[]; // for editing custome settings in non-json format until submit
  customSettingModel: CustomSetting; // for adding another custom setting
  customSettingModels: CustomSetting[];

  @Input() disabled: boolean = false;
  @Output() finish_edit = new EventEmitter<number>(); // inform parent that we are done

  categorySubscription: Subscription = new Subscription(); // get information about which category is currently selected
  selected_category: number = 0;

  hide_inactive: boolean = false;

  apiresponses = apiresponses;
  buttonfields = buttonfields;
  tooltips = tooltips;
  extrafields = extrafields;
  navfields = navfields;
  placeholders = placeholders;
  notifications = notifications;

  constructor(
    private formBuilder: FormBuilder,
    private resourcesService: ResourcesService,
    public library: FaIconLibrary,
  ) {
    library.addIconPacks(fas);
    this.recipeModel = new Recipe();
    this.recipes = [];

    this.customSettingModel = new CustomSetting();
    this.customSettingModels = [];
    this.categories = [];
  }

  ngOnInit(): void {
    // build form for adding another recipe
    this.addRecipeForm = this.formBuilder.group({
      previous_id: this.recipeModel.previous_id,
      name: [this.recipeModel.name, Validators.required],
      active: this.recipeModel.active,
      category_id: this.selected_category,
      time_fixed: this.recipeModel.time_fixed,
      time_per_batch: this.recipeModel.time_per_batch,
      batch_size: this.recipeModel.batch_size,
      customization: this.recipeModel.customization,
      same_day_needed: this.recipeModel.same_day_needed,
      protocol: this.recipeModel.protocol,
    });

    // build form for adding another recipe
    this.addParameterForm = this.formBuilder.group({
      name: ['', Validators.required]
    });

    this.customization = false; // disable custom parameter editing mode
    this.customization_recipe = 0;
    this.custom_settings_list = [] as any[]; // clear settings

    // receive changes to selected category
    this.categorySubscription = this.resourcesService.onCategorySelect.subscribe((selected_category: number) => {
      this.api_response = false;
      this.selected_category = selected_category; // category to edit recipes for
      this.getAllCategories();
      this.getRecipes();
    });

    // disable clicking refresh right away
    setTimeout(() => { this.enable_refresh = true; }, 5000);
  }

  ngOnDestroy(): void {
    this.categorySubscription?.unsubscribe();
  }

  getRecipes() {
    let form = { 'category_id': this.selected_category };

    this.resourcesService.getProcessRecipes(form).subscribe(

      {
        next: (res: any) => {
          this.api_response = true;
          this.recipes = res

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

    this.editRecipeForms = [];
    this.custom_settings_list = [] as any[];

    // enter django stored values into forms
    for (let i = 0; i < this.recipes.length; i++) {

      const _fixed = this.recipes[i].time_fixed.split(':');
      const _per_batch = this.recipes[i].time_per_batch.split(':');
      const fixed = _fixed[0] + ':' + _fixed[1];
      const per_batch = _per_batch[0] + ':' + _per_batch[1];

      this.editRecipeForms.push(this.formBuilder.group({
        previous_id: this.recipes[i].previous_id,
        id: this.recipes[i].id,
        name: this.recipes[i].name,
        active: this.recipes[i].active,
        category_id: this.selected_category, // is set previous to starting current page
        time_fixed: fixed,
        time_per_batch: per_batch,
        batch_size: [this.recipes[i].batch_size, {
          updateOn: 'blur',
          validators: [Validators.required, Validators.pattern("^[0-9]*$")],
        }],        
        customization: this.recipes[i].customization,
        custom_settings: this.recipes[i].custom_settings,
        same_day_needed: this.recipes[i].same_day_needed,
        protocol: this.recipes[i].protocol,
      }))     

      // parse JSON custom_settings and store in custom_settings_list
      if (this.recipes[i].custom_settings) { this.custom_settings_list.push(JSON.parse(this.recipes[i].custom_settings)) }
      else { this.custom_settings_list.push([]) }
    };

  }

  batch_size(i: number) { return this.editRecipeForms[i].get('batch_size'); }
  active(i: number) { return this.editRecipeForms[i].get('active'); }
  same_day_needed(i: number) { return this.editRecipeForms[i].get('same_day_needed'); }
  time_fixed(i: number) { return this.editRecipeForms[i].get('time_fixed'); }  
  time_per_batch(i: number) { return this.editRecipeForms[i].get('time_per_batch'); }
  get_id(i: number) { return this.editRecipeForms[i].get('id'); }
  get_name(i: number) { return this.editRecipeForms[i].get('name'); }  

  toggleProperty(formControlName: string, index: number) {
    const control = this.editRecipeForms[index].get(formControlName);
    if (control) {
      control.setValue(!control.value);
      control.markAsTouched();
    }
  }

  toggle_active(i: number) { this.toggleProperty('active', i); }
  toggle_same_day_needed(i: number) { this.toggleProperty('same_day_needed', i); }  

  click(event: any) {}

  refresh() {
    if (this.dorefresh) { return }
    this.api_response = false;
    this.dorefresh = true;
    this.enable_refresh = false;
    this.customization = false;
    setTimeout(() => { this.dorefresh = false; this.enable_refresh = true; }, 5000);
    this.getRecipes();
  }

  editProcessRecipeFormsSubmit() {

    for (let editRecipeForm of this.editRecipeForms!) {
      editRecipeForm.markAllAsTouched();

      if (!editRecipeForm.valid) { return; }
    };

    this.saving = true;

    let formData: any = [] as any[];

    // get data from forms
    for (let editRecipeForm of this.editRecipeForms!) {
      let data = editRecipeForm.getRawValue()
      data['time_fixed'] = data['time_fixed'] + ':00';
      data['time_per_batch'] = data['time_per_batch'] + ':00';

      formData.push(data);
    };

    formData.push(this.selected_category);

    this.resourcesService.editProcessRecipes(formData).subscribe(

      {
        next: (res: any) => {
          this.saving = true;
          this.save_success = true;
          setTimeout(() => { this.saving = false; }, 3000);
          setTimeout(() => { this.save_success = false; }, 3000);

          this.recipes = res;
          this.buildForms();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; }, 5000);
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );
  }


  deleteSampleTypeFormSubmit(index: number) {

    this.saving = true;

    const id = this.get_id(index)?.value;

    this.resourcesService.deleteProcessRecipe(id).subscribe(

      {
        next: (res: any) => {
          this.save_success = true;
          setTimeout(() => { this.saving = false; }, 3000);
          setTimeout(() => { this.save_success = false; }, 3000);

          this.customization = false;
          this.recipes.splice(index, 1);
          this.buildForms();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; }, 5000);
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  printNone(input: number) {
    return input ? input : extrafields.none;
  }

  addRecipeFormSubmit() {   

    const formData = this.addRecipeForm?.getRawValue();

    if (!formData['name'].length) { return; }

    formData['selected_category'] = this.selected_category;

    this.resourcesService.createProcessRecipe(formData).subscribe(

      {
        next: (res: any) => {
          this.save_success = true;
          setTimeout(() => { this.save_success = false; }, 5000);

          this.recipes = res;
          this.buildForms();

          this.addRecipeForm?.reset();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  // enable customization and define what parameters can be customized
  customRecipe(index: number) {
    this.customization_recipe = index;
    this.editCustomDummyForms = [] as any[]; // reset dummy forms

    // build dummy form for editing customizable parameters of current recipe
    this.editCustomDummyForms = this.custom_settings_list[index].map((custom_setting: CustomSetting) => this.formBuilder.group({
      parameter: [custom_setting.parameter],
      value: [custom_setting.value],
      unit: [custom_setting.unit],
      active: [custom_setting.active],
    }));

    this.customization = true;
  }

  // add customizable parameter to selected recipe and store in custom_settings_list
  addCustomParameter() {

    if (!this.addParameterForm.valid) { return; }

    const formData = this.addParameterForm.getRawValue();

    if (this.custom_settings_list[this.customization_recipe].length > 7) {
      this.error = extrafields.maxcustom;
      this.save_fail = true;
      setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
      return
    }

    let new_setting = {
      "parameter": formData['name'],
      "value": this.customSettingModel.value,
      "unit": this.customSettingModel.unit,
      "active": this.customSettingModel.active,
    };

    // add new parameter to custom_settings_list
    this.custom_settings_list[this.customization_recipe].push(new_setting)

    // remake the dummy forms for the new parameter
    this.customRecipe(this.customization_recipe)

    this.addParameterForm.reset();
  }

  confirmCustomParameter(index: number) {

    this.confirming = true;

    let custom_setting = {
      "parameter": this.editCustomDummyForms[index].controls['parameter'].value,
      "value": this.editCustomDummyForms[index].controls['value'].value,
      "unit": this.editCustomDummyForms[index].controls['unit'].value,
      "active": this.editCustomDummyForms[index].controls['active'].value,
    };

    this.custom_settings_list[this.customization_recipe][index] = custom_setting;

    let json = {};
    json = JSON.stringify(this.custom_settings_list[this.customization_recipe]);

    // enable customization in the recipe
    this.editRecipeForms[this.customization_recipe].controls['customization'].setValue(true)
    this.editRecipeForms[this.customization_recipe].controls['custom_settings'].setValue(json)

    setTimeout(() => { this.confirming = false; }, 500);
  }

  deleteCustomParameter(index: number) {
    this.custom_settings_list[this.customization_recipe].splice(index, 1)

    let json = {};
    json = JSON.stringify(this.custom_settings_list[this.customization_recipe]);
    this.editRecipeForms[this.customization_recipe].controls['custom_settings'].setValue(json);

    this.customRecipe(this.customization_recipe);
  }

  getAllCategories() {
    this.resourcesService.getProcessCategories(false).subscribe(

      {
        next: (res: any) => {
          this.categories = res
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.read_success = false;
          setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
        },
      }
    );
  }

  finish() {
    this.finish_edit.emit();
  }

  printCategory() {
    if (!this.categories) { return ''; }

    const category = this.categories.find(cat => cat.id === this.selected_category);
    return category ? category.name : '';    
  }

  toggleHideInactive() { this.hide_inactive = !this.hide_inactive }
}

