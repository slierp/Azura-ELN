import { Injectable, Output, EventEmitter, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { API_CLIENT } from '../core/api-client';
import { FormPayload } from '../core/api-types';
import { Category } from './models/category.model';
import { Operator } from './models/operator.model';
import { Qualification } from './models/qualification.model';
import { Recipe } from './models/recipe.model';
import { SampleType } from './models/sampletype.model';
import { Tool } from './models/tool.model';
import { ActiveResources } from './models/active-resources.model';

@Injectable({
  providedIn: 'root'
})
export class ResourcesServiceCore {

  private api = inject(API_CLIENT);

  @Output() onCategorySelect = new EventEmitter<number>();

  categoryChange(selected_category: number) {
    this.onCategorySelect.emit(selected_category);
  }

  createSampleType(formData: FormPayload): Observable<SampleType[]> {
    return this.api.post<SampleType[]>('/create-sampletype', formData);
  }

  getSampleTypes(active: boolean): Observable<SampleType[]> {
    return this.api.put<SampleType[]>('/get-sampletypes', active);
  }

  editSampleTypes(sampletypesData: FormPayload[]): Observable<SampleType[]> {
    return this.api.put<SampleType[]>('/edit-sampletypes', sampletypesData);
  }

  deleteSampleType(formData: FormPayload): Observable<SampleType[]> {
    return this.api.put<SampleType[]>('/delete-sampletype', formData);
  }

  createProcessCategory(formData: FormPayload): Observable<Category[]> {
    return this.api.post<Category[]>('/create-processcategory', formData);
  }

  getProcessCategories(active: boolean): Observable<Category[]> {
    return this.api.put<Category[]>('/get-processcategories', active);
  }

  editProcessCategories(formData: FormPayload[]): Observable<Category[]> {
    return this.api.put<Category[]>('/edit-processcategories', formData);
  }

  deleteProcessCategory(formData: FormPayload): Observable<Category[]> {
    return this.api.put<Category[]>('/delete-processcategory', formData);
  }

  createProcessRecipe(formData: FormPayload): Observable<Recipe[]> {
    return this.api.post<Recipe[]>('/create-processrecipe', formData);
  }

  getProcessRecipes(formData: FormPayload): Observable<Recipe[]> {
    return this.api.post<Recipe[]>('/get-processrecipes', formData);
  }

  editProcessRecipes(formData: FormPayload[]): Observable<Recipe[]> {
    return this.api.put<Recipe[]>('/edit-processrecipes', formData);
  }

  deleteProcessRecipe(index: number): Observable<void> {
    // Backend `DeleteProcessRecipeView` answers an empty 200 — the component
    // splices its local list instead of re-assigning from the response.
    return this.api.put<void>('/delete-processrecipe', index);
  }

  getTools(active: boolean): Observable<Tool[]> {
    return this.api.put<Tool[]>('/get-tools', active);
  }

  createTool(formData: FormPayload): Observable<Tool[]> {
    return this.api.post<Tool[]>('/create-tool', formData);
  }

  editTools(formData: FormPayload[]): Observable<Tool[]> {
    return this.api.put<Tool[]>('/edit-tools', formData);
  }

  deleteTool(formData: FormPayload): Observable<Tool[]> {
    return this.api.put<Tool[]>('/delete-tool', formData);
  }

  getOperators(active: boolean): Observable<Operator[]> {
    return this.api.put<Operator[]>('/get-operators', active);
  }

  createOperator(formData: FormPayload): Observable<Operator[]> {
    return this.api.post<Operator[]>('/create-operator', formData);
  }

  editOperators(formData: FormPayload[]): Observable<Operator[]> {
    return this.api.put<Operator[]>('/edit-operators', formData);
  }

  deleteOperator(formData: FormPayload): Observable<Operator[]> {
    return this.api.put<Operator[]>('/delete-operator', formData);
  }

  addQualification(formData: FormPayload): Observable<Qualification[]> {
    return this.api.post<Qualification[]>('/add-qualification', formData);
  }

  deleteQualification(index: number): Observable<Qualification[]> {
    return this.api.post<Qualification[]>('/delete-qualification', index);
  }

  getActiveResources(): Observable<ActiveResources> {
    return this.api.get<ActiveResources>('/get-active-resources');
  }

  limitTimeInputStartEnd(startTime: string, endTime: string) {
    // Limit time changes to 15 min and end_time >= start_time
    const [hourStart, minuteStart] = startTime.split(":");
    const [hourEnd, minuteEnd] = endTime.split(":");

    const hourStartInt = parseInt(hourStart);    
    const hourEndInt = parseInt(hourEnd);     
    const newMinuteStartInt = (((parseInt(minuteStart) + 7.5) / 15 | 0) * 15) % 60;
    const newMinuteEndInt = (((parseInt(minuteEnd) + 7.5) / 15 | 0) * 15) % 60;

    const newStartTime = `${hourStartInt.toString().padStart(2, '0')}:${newMinuteStartInt.toString().padStart(2, '0')}`;
    const newEndTime = `${hourEndInt.toString().padStart(2, '0')}:${newMinuteEndInt.toString().padStart(2, '0')}`;

    if (hourEndInt > hourStartInt || (hourEndInt === hourStartInt && newMinuteEndInt >= newMinuteStartInt)) {
      return [newStartTime, newEndTime];
    } else {
      return [newStartTime, newStartTime];
    }    
  }

  convertFromUTCTime(input: string, timezone: string) {
    if (!input) { return ''; }

    // need current date for proper time conversion (winter/summer time)
    const today = new Date().toISOString().split('T')[0];
    const localDate = new Date(`${today}T${input}:00.000Z`);
    return localDate.toLocaleString('sv', { timeZone: timezone, hour: '2-digit', minute: '2-digit' });
  }

  convertAndFormatFromUTCTime(input: string, locale: string, timezone: string) {
    if (!input) { return ''; }

    // need current date for proper time conversion (winter/summer time)
    const today = new Date().toISOString().split('T')[0];
    const localDate = new Date(`${today}T${input}:00.000Z`);
    return localDate.toLocaleString(locale, { timeZone: timezone, hour: '2-digit', minute: '2-digit' });
  }

}
