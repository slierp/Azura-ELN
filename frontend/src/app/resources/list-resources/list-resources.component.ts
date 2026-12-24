import { Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { ResourcesService } from '../resources.service';
import { Category } from '../models/category.model';
import { Recipe } from '../models/recipe.model';
import { Tool } from '../models/tool.model';
import { Operator } from '../models/operator.model';
import { Qualification } from '../models/qualification.model';
import { navfields, apiresponses, buttonfields } from '../resources.enums';
import { tooltips, extrafields } from './list-resources.enums';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { RouterLink } from '@angular/router';
import { PageHeaderComponent } from '../../shared/page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';

@Component({
    selector: 'app-list-resources',
    imports: [
        TooltipDirective, FontAwesomeModule, RouterLink, PageHeaderComponent, NotificationDirective
    ],
    templateUrl: './list-resources.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './list-resources.component.css'
})
export class ListResourcesComponent implements OnInit {
  private _categories: Category[] = [];
  private _recipes: Recipe[] = [];
  private _tools: Tool[] = [];
  private _operators: Operator[] = [];
  private _qualifications: Qualification[] = [];

  public categories: Category[] = [];
  public recipes: Recipe[] = [];
  public tools: Tool[] = [];
  public operators: Operator[] = [];
  public qualifications: Qualification[] = [];

  public api_response: boolean = false;
  public read_success: boolean = true;
  public error: string = '';

  public branches_selection: any[] = []; // list of categories that user sees
  public breadcrumbs = [{ "Name": navfields.root, "id": 0 }];
  public subcategories: number[] = []; // list of the number of subcategories a category has

  public tooltips = tooltips;
  public navfields = navfields;
  public extrafields = extrafields;
  public apiresponses = apiresponses;
  public buttonfields = buttonfields;

  public page_section: string = 'resources';
  public page_component: string = 'overview';
  public page_privileges: number = 0;

  private grid_hashmap: Map<number, Category[]> = new Map();
  public grid_rows: any[] | undefined = [];

  constructor(
    private resourcesService: ResourcesService,
    private library: FaIconLibrary
  ) {
    library.addIconPacks(fas);
  }

  ngOnInit(): void {
    this.getActiveResources();
  }

  getActiveResources() {
    this.resourcesService.getActiveResources().subscribe({
      next: (res: any) => {
        if (!res) {
          this.api_response = true;
          return;
        }

        this._categories = res.categories || [];
        this._recipes = res.recipes || [];
        this._qualifications = res.qualifications || [];
        this._tools = res.tools || [];
        this._operators = res.operators || [];

        this.processCategories();
        this.processRecipes();
        this.processQualifications();
        this.makeGridSource();

        this.api_response = true;
      },
      error: (err) => {
        this.error = `Error ${err.status}: ${err.message}`;
        this.read_success = false;
        this.api_response = true;
        setTimeout(() => {
          this.read_success = true;
          this.error = '';
        }, 10000);
      }
    });
  }

  processCategories() {
    for (const category of this._categories) {
      this.categories.push(new Category(category.id, category.name, category.parent_id || 0));
    }     
  }

  processRecipes() {
    for (const recipe of this._recipes) {
      this.recipes.push(new Recipe(recipe.id, recipe.name, recipe.category_id));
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

  makeHierarchyTree(input: Map<number, Category[]>, key: number, result: any[], level = 0): any[] {
    const children = input.get(key);

    if (!children) return [];

    for (const child of children) {
      result.push({ ...child, level });
      this.makeHierarchyTree(input, child.id, result, level + 1);
    }

    return result;
  }

  makeGridSource() {
    let inputData: Category[] = [...this.categories];

    for (const category of inputData) {
      if (!category.parent_id) category.parent_id = 0;
    }

    for (const category of inputData) {
      if (!this.grid_hashmap.has(category.parent_id)) {
        this.grid_hashmap.set(category.parent_id, []);
      }
    }

    for (const category of inputData) {
      const parentCategories = this.grid_hashmap.get(category.parent_id);
      if (parentCategories) {
        parentCategories.push(category);
      }
    }

    this.grid_rows = this.makeHierarchyTree(this.grid_hashmap, 0, []);

    this.grid_rows?.forEach((category: any) => {
      category.recipes = this.recipes.filter(recipe => recipe.category_id === category.id).map(recipe => recipe.name);
      category.tools = this.tools.filter(tool => tool.category_id.includes(category.id)).map(tool => tool.name);
      category.operators = this.operators.filter(operator => operator.category_id.includes(category.id)).map(operator => operator.name);
    });
  }
}
