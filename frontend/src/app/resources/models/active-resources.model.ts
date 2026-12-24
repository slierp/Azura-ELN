import { Category } from './category.model';
import { Qualification } from './qualification.model';
import { Recipe } from './recipe.model';
import { Tool } from './tool.model';
import { Operator } from './operator.model';

// Prompt 04, cluster G: response shape of `get-active-resources`
// (backend `GetActiveResourcesView` — five ordered/filtered lists in one body).
export class ActiveResources {
  categories: Category[] = [];
  recipes: Recipe[] = [];
  qualifications: Qualification[] = [];
  tools: Tool[] = [];
  operators: Operator[] = [];
}