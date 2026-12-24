import { Injectable, Inject, Output, EventEmitter, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

import { AppService } from '../app.service';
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

  requestOptions = { withCredentials: true };


  djangoURL: string = '';

  @Output() onCategorySelect = new EventEmitter<number>();

  constructor(
    private appService: AppService,    
    private http: HttpClient,
    @Inject(DOCUMENT) private _doc: Document) {
    this.djangoURL = this.appService.getBackendURL();
  }

  categoryChange(selected_category: number) {
    this.onCategorySelect.emit(selected_category);
  }

  createSampleType(formData: FormPayload): Observable<SampleType[]> {
    return this.http.post<SampleType[]>(`${this.djangoURL}/create-sampletype`, formData, this.requestOptions);
  }

  getSampleTypes(active: boolean): Observable<SampleType[]> {
    return this.http.put<SampleType[]>(`${this.djangoURL}/get-sampletypes`, active, this.requestOptions);
  }

  editSampleTypes(sampletypesData: FormPayload[]): Observable<SampleType[]> {
    return this.http.put<SampleType[]>(`${this.djangoURL}/edit-sampletypes`, sampletypesData, this.requestOptions);
  }

  deleteSampleType(formData: FormPayload): Observable<SampleType[]> {
    return this.http.put<SampleType[]>(`${this.djangoURL}/delete-sampletype`, formData, this.requestOptions);
  }

  createProcessCategory(formData: FormPayload): Observable<Category[]> {
    return this.http.post<Category[]>(`${this.djangoURL}/create-processcategory`, formData, this.requestOptions);
  }

  getProcessCategories(active: boolean): Observable<Category[]> {
    return this.http.put<Category[]>(`${this.djangoURL}/get-processcategories`, active, this.requestOptions);
  }

  editProcessCategories(formData: FormPayload[]): Observable<Category[]> {
    return this.http.put<Category[]>(`${this.djangoURL}/edit-processcategories`, formData, this.requestOptions);
  }

  deleteProcessCategory(formData: FormPayload): Observable<Category[]> {
    return this.http.put<Category[]>(`${this.djangoURL}/delete-processcategory`, formData, this.requestOptions);
  }

  createProcessRecipe(formData: FormPayload): Observable<Recipe[]> {
    return this.http.post<Recipe[]>(`${this.djangoURL}/create-processrecipe`, formData, this.requestOptions);
  }

  getProcessRecipes(formData: FormPayload): Observable<Recipe[]> {
    return this.http.post<Recipe[]>(`${this.djangoURL}/get-processrecipes`, formData, this.requestOptions);
  }

  editProcessRecipes(formData: FormPayload[]): Observable<Recipe[]> {
    return this.http.put<Recipe[]>(`${this.djangoURL}/edit-processrecipes`, formData, this.requestOptions);
  }

  deleteProcessRecipe(index: number): Observable<void> {
    // Backend `DeleteProcessRecipeView` answers an empty 200 — the component
    // splices its local list instead of re-assigning from the response.
    return this.http.put<void>(`${this.djangoURL}/delete-processrecipe`, index, this.requestOptions);
  }

  getTools(active: boolean): Observable<Tool[]> {
    return this.http.put<Tool[]>(`${this.djangoURL}/get-tools`, active, this.requestOptions);
  }

  createTool(formData: FormPayload): Observable<Tool[]> {
    return this.http.post<Tool[]>(`${this.djangoURL}/create-tool`, formData, this.requestOptions);
  }

  editTools(formData: FormPayload[]): Observable<Tool[]> {
    return this.http.put<Tool[]>(`${this.djangoURL}/edit-tools`, formData, this.requestOptions);
  }

  deleteTool(formData: FormPayload): Observable<Tool[]> {
    return this.http.put<Tool[]>(`${this.djangoURL}/delete-tool`, formData, this.requestOptions);
  }

  getOperators(active: boolean): Observable<Operator[]> {
    return this.http.put<Operator[]>(`${this.djangoURL}/get-operators`, active, this.requestOptions);
  }

  createOperator(formData: FormPayload): Observable<Operator[]> {
    return this.http.post<Operator[]>(`${this.djangoURL}/create-operator`, formData, this.requestOptions);
  }

  editOperators(formData: FormPayload[]): Observable<Operator[]> {
    return this.http.put<Operator[]>(`${this.djangoURL}/edit-operators`, formData, this.requestOptions);
  }

  deleteOperator(formData: FormPayload): Observable<Operator[]> {
    return this.http.put<Operator[]>(`${this.djangoURL}/delete-operator`, formData, this.requestOptions);
  }

  addQualification(formData: FormPayload): Observable<Qualification[]> {
    return this.http.post<Qualification[]>(`${this.djangoURL}/add-qualification`, formData, this.requestOptions);
  }

  deleteQualification(index: number): Observable<Qualification[]> {
    return this.http.post<Qualification[]>(`${this.djangoURL}/delete-qualification`, index, this.requestOptions);
  }

  getActiveResources(): Observable<ActiveResources> {
    return this.http.get<ActiveResources>(`${this.djangoURL}/get-active-resources`, this.requestOptions);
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
