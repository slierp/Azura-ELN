import { Component, OnInit, Input, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder,ReactiveFormsModule, FormGroup } from '@angular/forms';
import { ResourcesService } from '../../resources.service';
import { Category, ConfirmDelete } from '../../models/category.model'
import { navfields, apiresponses, buttonfields } from '../../resources.enums'
import { tooltips, extrafields, placeholders } from '../processes.enums'
import { TooltipDirective } from '../../../ui/tooltip.directive';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { RouterLink } from '@angular/router';
import { NgClass } from '@angular/common';
import { NotificationDirective } from '../../../ui/notification.directive';
import { describeApiError } from '../../../shared/api-error';

@Component({
    selector: 'app-categories',
    imports: [TooltipDirective, FontAwesomeModule, RouterLink, NgClass, ReactiveFormsModule, NotificationDirective],
    templateUrl: './categories.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './categories.component.css'
})
export class CategoriesComponent implements OnInit {

  public categories: Category[]; // for receiving django objects
  addCategoryForm: FormGroup | null = null; // for adding another category
  categoryModel: Category; // for adding another category
  editCategoryForms: FormGroup[] = []; // for editing all categories

  read_success: boolean = true;
  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  dorefresh: boolean = false;
  enable_refresh: boolean = false;
  api_response: boolean = false;
  error: string = '';

  branches_selection: any[] = []; // list of categories that user sees
  breadcrumbs = [{ "Name": navfields.root, "id": 0 }];
  subcategories: number[] = []; // list of the number of subcategories a category has

  @Input() disabled: boolean = false;

  hide_inactive: boolean = false;
  confirm_delete: ConfirmDelete;

  apiresponses = apiresponses;
  buttonfields = buttonfields;
  tooltips = tooltips;
  extrafields = extrafields;
  navfields = navfields;
  placeholders = placeholders;

  view_mode: number = 0;
  selected: number = 0;
  edit_restrictions: number = -1;

  prefixIndexSelection: boolean[] = []; // select which runsheet prefixes may be accessed
  prefixes: string[] = [];

  constructor(
    private formBuilder: FormBuilder,
    private resourcesService: ResourcesService,
    public library: FaIconLibrary, 
  ) {
    library.addIconPacks(fas);
    this.confirm_delete = new ConfirmDelete();
    this.categoryModel = new Category();
    this.categories = [];
  }

  ngOnInit(): void {

    this.initAddCategoryForm();

    this.prefixes = Array.from({ length: 26 }, (_, i) => String.fromCharCode(i + 65));
    this.prefixIndexSelection = new Array(this.prefixes.length).fill(false)

    this.getAllCategories();

    // disable clicking refresh right away
    setTimeout(() => { this.enable_refresh = true; }, 5000);
  }

  initAddCategoryForm(): void {
    // build form for adding another category
    this.addCategoryForm = this.formBuilder.group({
      previous_id: this.categoryModel.previous_id,
      name: this.categoryModel.name,
      active: this.categoryModel.active,
      parent_id: this.categoryModel.parent_id,
      operator: this.categoryModel.operator,
      tool: this.categoryModel.tool,
      groups: this.categoryModel.groups,
      dependency: this.categoryModel.dependency,
      time: this.categoryModel.time,
      chain: this.categoryModel.chain,
      restrict_access: this.categoryModel.restrict_access,
      runsheet_access: this.categoryModel.runsheet_access,
    });    
  }

  name(i: number) { return this.branches_selection[i].get('name').value; }
  tool(i: number) { return this.branches_selection[i].get('tool'); }
  operator(i: number) { return this.branches_selection[i].get('operator'); }
  dependency(i: number) { return this.branches_selection[i].get('dependency'); }
  chain(i: number) { return this.branches_selection[i].get('chain'); }
  time(i: number) { return this.branches_selection[i].get('time'); }
  groups(i: number) { return this.branches_selection[i].get('groups'); }
  active(i: number) { return this.branches_selection[i].get('active'); }
  restrict_access(i: number) { return this.branches_selection[i].get('restrict_access'); }
  runsheet_access(i: number) { return this.branches_selection[i].get('runsheet_access').value; }

  toggleProperty(formControlName: string, index: number) {
    const control = this.branches_selection[index].get(formControlName);
    if (control) {
      control.setValue(!control.value);
      control.markAsTouched();
    }
  }

  toggle_tool(i: number) { this.toggleProperty('tool', i); }
  toggle_operator(i: number) { this.toggleProperty('operator', i); }
  toggle_dependency(i: number) { this.toggleProperty('dependency', i); }
  toggle_chain(i: number) { this.toggleProperty('chain', i); }
  toggle_time(i: number) { this.toggleProperty('time', i); }  
  toggle_groups(i: number) { this.toggleProperty('groups', i); }
  toggle_active(i: number) { this.toggleProperty('active', i); }          
  toggle_restrict_access(i: number) { this.toggleProperty('restrict_access', i); } 

  subCategoriesView(index: number) {

    // add name of selected category to breadcrumb
    this.breadcrumbs.push({
      "Name": this.branches_selection[index].controls['name'].value,
      "id": this.branches_selection[index].controls['id'].value
    });

    this.subcategories = [];

    let parent_id = this.branches_selection[index].controls['id'].value

    // generate new selection list from child items or empty list if there are none
    this.branches_selection = [];

    for (let branch of this.editCategoryForms!) {
      if (branch.controls['parent_id'].value == parent_id) {
        this.branches_selection.push(branch);

        // count number of subcategories the root category has
        let i = 0;
        let id = branch.controls['id'].value;
        for (let branch2 of this.editCategoryForms!) {
          if (branch2.controls['parent_id'].value == id) {
            i++;
          }
        }

        this.subcategories.push(i);
      }
    }
  }

  goUpTree() {

    this.subcategories = [];

    let current_id = this.breadcrumbs[this.breadcrumbs.length-1].id
    let parent_id = null;

    for (let category of this.categories) {
      if (category.id == current_id) {
        parent_id = category.parent_id;
        break;
      }
    }

    // generate new selection list from child items or empty list if there are none
    this.branches_selection = [];

    for (let branch of this.editCategoryForms!) {
      if (branch.controls['parent_id'].value == parent_id) {
        this.branches_selection.push(branch);

        // count number of subcategories the root category has
        let i = 0;
        let id = branch.controls['id'].value;
        for (let branch2 of this.editCategoryForms!) {
          if (branch2.controls['parent_id'].value == id) {
            i++;
          }
        }

        this.subcategories.push(i);
      }
    }

    // remove name of subcategory from breadcrumb
    this.breadcrumbs.pop();
    this.view_mode = 0;
  }

  resetTree() {
    this.branches_selection = [];
    this.subcategories = [];

    for (let branch of this.editCategoryForms!) {

      // find root by adding branches without parent
      if (branch.controls['parent_id'].value == null) {
        this.branches_selection.push(branch);

        // count number of subcategories the root category has
        let i = 0;
        let id = branch.controls['id'].value;
        for (let branch2 of this.editCategoryForms!) {
          if (branch2.controls['parent_id'].value == id) {
            i++;
          }
        }

        this.subcategories.push(i);
      }
    }

    this.breadcrumbs = [{ "Name": navfields.root, "id": 0 }];
    this.view_mode = 0;
  }

  refresh() {
    if (this.dorefresh) { return }
    this.api_response = false;
    this.dorefresh = true;
    this.enable_refresh = false;
    this.view_mode = 0;
    setTimeout(() => { this.dorefresh = false; this.enable_refresh = true; }, 5000);
    this.getAllCategories();
    this.view_mode = 0;
  }

  printNone(input: number) {
    return input ? input : '-';
  }

  addCategoryFormSubmit() {

    const formData = this.addCategoryForm?.getRawValue();

    if (!formData['name'].length) { return; }

    // add id of parent item
    let parent_id: number|null = this.breadcrumbs[this.breadcrumbs.length - 1].id;

    if (parent_id == 0) { parent_id = null; }

    formData['parent_id'] = parent_id;

    this.enable_refresh = false;

    this.resourcesService.createProcessCategory(formData).subscribe(

      {
        next: (res: any) => {

          this.save_success = true;
          setTimeout(() => { this.save_success = false; this.enable_refresh = true; }, 3000);

          this.categories = res;
          this.buildForms();

          this.addCategoryForm?.reset();

        },
        error: (err) => {

          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.error = ''; this.enable_refresh = true; }, 5000);

        },
      }
    );

  }

  getAllCategories() {
    this.resourcesService.getProcessCategories(false).subscribe(

      {
        next: (res: any) => {
          this.api_response = true;
          this.categories = res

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
    this.editCategoryForms = this.categories.map((category: Category) =>
      this.formBuilder.group({
        previous_id: [category.previous_id],
        id: [category.id],
        name: [category.name],
        active: [category.active],
        parent_id: [category.parent_id],
        operator: [category.operator],
        tool: [category.tool],
        groups: [category.groups],
        dependency: [category.dependency],
        time: [category.time],
        chain: [category.chain],
        restrict_access: [category.restrict_access],
        runsheet_access: [category.runsheet_access]
      })
    );
    
    this.resetTree();
  }

  editProcessCategoryFormsSubmit() {

    this.saving = true;

    var formData = [] as any[];

    // get data from forms
    for (let branch of this.branches_selection) {
      formData.push(branch.getRawValue());
    };

    this.enable_refresh = false;

    this.resourcesService.editProcessCategories(formData).subscribe(

      {
        next: (res: any) => {
          this.save_success = true;
          this.enable_refresh = false;
          setTimeout(() => { this.saving = false; this.save_success = false; this.enable_refresh = true; }, 3000);

          this.categories = res;
          this.buildForms();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; this.enable_refresh = true; }, 5000);
        },
      }

    );

  }

  editRecipes(id: number) {
    const selected_id = this.branches_selection[id].controls['id'].value
    this.resourcesService.categoryChange(selected_id);
  }

  toggleHideInactive() { this.hide_inactive = !this.hide_inactive }

  checkDelete(index: number) {

    if (this.confirm_delete.id == index && this.confirm_delete.confirm) { return false; }

    return true;
  }

  askConfirmDelete(index: number) {

    setTimeout(() => {

      this.confirm_delete.id = index;
      this.confirm_delete.confirm = true;

      setTimeout(() => { this.confirm_delete.id = -1; this.confirm_delete.confirm = false; }, 10000);

    }, 1000);

  }

  deleteProcessCategoryFormSubmit(index: number) {

    this.saving = true;

    this.enable_refresh = false;

    const category_id: number = this.branches_selection[index].get('id').value;

    this.confirm_delete.id = -1;
    this.confirm_delete.confirm = false;

    let form = { 'category_id': category_id };

    this.resourcesService.deleteProcessCategory(form).subscribe(

      {
        next: (res: any) => {
          this.save_success = true;
          this.enable_refresh = false;
          setTimeout(() => { this.saving = false; this.save_success = false; this.enable_refresh = true; }, 3000);

          this.categories = res;
          this.buildForms();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; this.enable_refresh = true; }, 5000);
        },
      }

    );

  }

  editCategory(index: number) {   
    this.selected = index;

    let boolArray = this.resourcesService.intToBoolArray(this.runsheet_access(index)).reverse();

    this.prefixIndexSelection = new Array(this.prefixes.length).fill(false)

    this.prefixIndexSelection = Array.from({ length: this.prefixes.length }, (_, i) => boolArray[i] || false);
    
    this.view_mode = 1;    
  }

  confirmRestrictions() {
    let checkboxes = Object.assign([], this.prefixIndexSelection); // create clone
    let selection = this.resourcesService.boolArrayToInt(checkboxes.reverse());
    this.branches_selection[this.selected].controls['runsheet_access'].setValue(selection)
  }

  setAllCheckboxes(state: boolean) {
    this.prefixIndexSelection.fill(state);
  }

  exitEdit() {
    this.selected = 0;
    this.view_mode = 0;
  }
}
