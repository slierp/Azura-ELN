import { inject, Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { ResourcesService } from '../resources.service';
import { FormBuilder } from '@angular/forms';
import { Category } from '../models/category.model';
import { Recipe } from '../models/recipe.model';
import { Tool } from '../models/tool.model';
import { Operator } from '../models/operator.model';
import { Qualification } from '../models/qualification.model'
import { navfields, apiresponses, buttonfields, privileges } from '../resources.enums'
import { tooltips, extrafields } from './qualifications.enums'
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
    selector: 'app-qualifications',
    imports: [TooltipDirective, FontAwesomeModule, RouterLink, PageShellComponent, EmptyStateComponent, SkeletonTableComponent],
    providers: [RefreshGuardService],
    templateUrl: './qualifications.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './qualifications.component.css'
})
export class QualificationsComponent implements OnInit {
  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);
  // CRUD feedback + refresh cooldown come from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);
  public readonly refreshGuard = inject(RefreshGuardService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  // Prompt 04, cluster G: these receive the `get-active-resources` lists
  // (ActiveResources) — typed instead of `any`.
  public _categories: Category[] = [];
  public _recipes: Recipe[] = [];
  public _tools: Tool[] = [];
  public _operators: Operator[] = [];
  public _qualifications: Qualification[] = [];
  categories: Category[] = [];
  tools: Tool[] = [];
  operators: Operator[] = [];
  qualifications: Qualification[] = [];

  qualModel: Qualification; // for adding another item

  // `api_response` gates the table render; the CRUD feedback flags
  // (read_success/save_success/save_fail) and the refresh cooldown moved to the
  // cluster C services (prompt 04).
  api_response: boolean = false;
  disabled: boolean = false;

  branches_selection: any[] = []; // list of categories that user sees
  breadcrumbs = [{ "Name": navfields.root, "id": 0 }];
  subcategories: number[] = []; // list of the number of subcategories a category has
  selected_category: number = 1;
  category_selected: boolean = false;
  qualifications_selection: any[] = [];
  types = [extrafields.tool, extrafields.operator]
  item_selection: any[] = [];
  add_disable: boolean = true;
  selected_type: number = -1;
  selected_item: any = {};

  tooltips = tooltips;
  navfields = navfields;
  extrafields = extrafields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  privileges = privileges;

  grid_hashmap: Map<number, any[]> = new Map();
  grid_rows: any[] | undefined = [];

  view_mode: boolean = true;

  page_section: string = 'resources';
  page_component: string = 'qualifications';
  page_privileges: number = 1;

  constructor(
    private resourcesService: ResourcesService,
    private formBuilder: FormBuilder,
  ) {
    this.qualModel = new Qualification();
  }

  ngOnInit(): void {
    this.session.refresh();
    if (!this.session.canEdit()) { this.disabled = true; }
    this.getAllQualifications();

    // disable clicking refresh right away (prompt 04, cluster C)
    this.refreshGuard.lock();
  }

  getAllQualifications() {
    this.resourcesService.getActiveResources().subscribe(

      {
        next: (res) => {


          if (res == null) { this.api_response = true; return; }          
          
          this.resetData();

          this._categories = res.categories;
          this._recipes = res.recipes;
          this._qualifications = res.qualifications;
          this._tools = res.tools;
          this._operators = res.operators;

          this.processCategories();
          this.processQualifications();
          this.makeGridSource();

          this.api_response = true;       
        },
        error: (err) => {
          this.api_response = true;
          this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        },
      }

    );
  }


  resetData() {
    this.tools = [];
    this.operators = [];
    this.qualifications = [];
    this.grid_hashmap = new Map();
    this.grid_rows = [];
  }

  processCategories() {
    this.categories = [];

    for (const category of this._categories) {
      this.categories.push(new Category(category.id, category.name, category.parent_id));
    }    
  }

  processQualifications() {

    for (const qualification of this._qualifications) {
      this.qualifications.push(new Qualification(qualification.id, qualification.object_type, qualification.object_id, qualification.category_id));
    }
    
    for (const tool of this._tools) {      
      let category_id: number[] = [];

      this.qualifications.forEach((element, element_index) => {
        if (element.object_id === tool.id && element.object_type === 0) {
          category_id.push(element.category_id);
        }
      });      

      this.tools.push(new Tool(tool.id, tool.name, category_id));
    }
    
    for (const operator of this._operators) {      
      let category_id: number[] = [];

      this.qualifications.forEach((element, element_index) => {
        if (element.object_id === operator.id && element.object_type === 1) {
          category_id.push(element.category_id);
        }
      });      

      this.operators.push(new Operator(operator.id, operator.name, category_id));
    }
  }  

  refresh() {
    this.refreshGuard.lock();
    this.api_response = false;
    this.getAllQualifications();
  }

  printNone(input: number) {
    return input ? input : '-';
  }

  selectCategory(index: number) {

    if(this.grid_rows) { this.selected_category = this.grid_rows[index].id; }

    this.view_mode = false;
    this.category_selected = true;

    // Load qualifications for the currently selected category
    this.qualifications_selection = [];

    for (let qual of this.qualifications) {
      if (qual.category_id == this.selected_category) {
        this.qualifications_selection.push(qual);
      }
    }
  }

  printName(type: number, id: number) {
    let output = 'Error';

    if (type == 0) { // item is a tool
      for (let tool of this.tools) {
        if (tool.id == id) {
          output = tool.name;
        }
      }
    }
    else if (type == 1) { // item is an operator
      for (let oper of this.operators) {
        if (oper.id == id) {
          output = oper.name;
        }
      }
    }

    return output;
  }

  itemTypeSelection(event: Event) {
    const selected_index = (event.target as HTMLSelectElement).selectedIndex - 1;

    if (selected_index === 0) {
      this.selected_type = 0;
      this.item_selection = this.tools;
    }
    else if (selected_index === 1) {
      this.selected_type = 1;
      this.item_selection = this.operators;
    }
  }

  itemSelection(event: Event) {
    const selected_index = (event.target as HTMLSelectElement).selectedIndex - 1;
    this.selected_item = this.item_selection[selected_index];
    this.add_disable = false;
  }

  addQualification() {
    this.add_disable = true;

    let formData: { [key:string]: string | number} = {};
    formData['object_type'] = this.selected_type;
    formData['object_id'] = this.selected_item.id;
    formData['category_id'] = this.selected_category;

    this.resourcesService.addQualification(formData).subscribe(

      {
        next: (res) => {
          this.add_disable = false;

          this.notify.success(apiresponses.save_success);

          this._qualifications = res;
          this.qualifications_selection = [];

          for (let qual of this._qualifications) {
            if (qual.category_id == this.selected_category) {
              this.qualifications_selection.push(qual);
            }
          }

          this.resetData();
          this.processQualifications();
          this.makeGridSource();          
        },
        error: (err) => {
          this.add_disable = false;

          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        },
      }
    );
  }

  deleteQualification(index: number) {

    var qualId = this.qualifications_selection[index].id;

    this.resourcesService.deleteQualification(qualId).subscribe(

      {
        next: (res) => {
          this.notify.success(apiresponses.save_success);

          this._qualifications = res;
          this.qualifications_selection = [];

          for (let qual of this._qualifications) {
            if (qual.category_id == this.selected_category) {
              this.qualifications_selection.push(qual);
            }
          }

          this.resetData(); 
          this.processQualifications();
          this.makeGridSource();
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        },
      }
    );

  }

  makeHieratchyTree(input: Map<number, any[]>, key: number, result: any[], level = 0) {

    const children = input.get(key);
    // check if node has children
    if (children === undefined) {
      return;
    }
  
    // go through sorted array and check if there is any items
    for (let i = 0; i < children.length; i++) {
      // add item to result and check if it’s a parent for someone
      result.push({
        ...children[i],
        level
      });
      // recursion for multilevel tree
      this.makeHieratchyTree(input, children[i].id, result, level + 1);
    }
  
    return result;
  }

  makeGridSource() {

    let inputData: any[] = this.categories;

    for (let i = 0; i < inputData.length; i++) {

      // replace null valued parent_id for number zero
      if (!inputData[i].parent_id) {
        inputData[i].parent_id = 0;
      }

    }

    for (let i = 0; i < inputData.length; i++) {

      // make empty list if parent_id key does not exist
      if (this.grid_hashmap.get(inputData[i].parent_id) === undefined) {
        let key = inputData[i].parent_id   
        this.grid_hashmap.set(key,[]);
      }

    }

    for (let i = 0; i < inputData.length; i++) {

      let key = inputData[i].parent_id
      let category_list = this.grid_hashmap.get(key);
      category_list?.push(inputData[i]);
      
      // make hashmap based on parent_id as key
      if(category_list) {
        this.grid_hashmap.set(key,category_list);
      }
    }    

    this.grid_rows = this.makeHieratchyTree(this.grid_hashmap, 0, []); 

    this.grid_rows?.forEach((category: any) => {

      category.tools = [];      
      this.tools.forEach((tool: any) => {
        if (tool.category_id.includes(category.id)) { category.tools.push(tool.name) }
      });
      
      category.operators = [];      
      this.operators.forEach((operator: any) => {
        if (operator.category_id.includes(category.id)) { category.operators.push(operator.name) }
      });      

    });

  }  

}
