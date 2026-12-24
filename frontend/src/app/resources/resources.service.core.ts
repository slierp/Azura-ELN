import { Injectable, Inject, Output, EventEmitter, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../app.environment';

import { AppService } from '../app.service';

@Injectable({
  providedIn: 'root'
})
export class ResourcesServiceCore {

  requestOptions = { withCredentials: true };

  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';
  type: string = environment.COOKIE_VALUE;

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

  createSampleType(formData: any) {
    return this.http.post(`${this.djangoURL}/create-sampletype`, formData, this.requestOptions);
  }

  getSampleTypes(active: boolean) {
    return this.http.put(`${this.djangoURL}/get-sampletypes`, active, this.requestOptions);
  }

  editSampleTypes(sampletypesData: any) {
    return this.http.put(`${this.djangoURL}/edit-sampletypes`, sampletypesData, this.requestOptions);
  }

  deleteSampleType(formData: any) {
    return this.http.put(`${this.djangoURL}/delete-sampletype`, formData, this.requestOptions);
  }

  createProcessCategory(formData: any) {
    return this.http.post(`${this.djangoURL}/create-processcategory`, formData, this.requestOptions);
  }

  getProcessCategories(active: boolean) {
    return this.http.put(`${this.djangoURL}/get-processcategories`, active, this.requestOptions);
  }

  editProcessCategories(formData: any) {
    return this.http.put(`${this.djangoURL}/edit-processcategories`, formData, this.requestOptions);
  }

  deleteProcessCategory(formData: any) {
    return this.http.put(`${this.djangoURL}/delete-processcategory`, formData, this.requestOptions);
  }

  createProcessRecipe(formData: any) {
    return this.http.post(`${this.djangoURL}/create-processrecipe`, formData, this.requestOptions);
  }

  getProcessRecipes(formData: any) {
    return this.http.post(`${this.djangoURL}/get-processrecipes`, formData, this.requestOptions);
  }

  editProcessRecipes(formData: any) {
    return this.http.put(`${this.djangoURL}/edit-processrecipes`, formData, this.requestOptions);
  }

  deleteProcessRecipe(index: number) {
    return this.http.put(`${this.djangoURL}/delete-processrecipe`, index, this.requestOptions);
  }

  getTools(active: boolean) {
    return this.http.put(`${this.djangoURL}/get-tools`, active, this.requestOptions);
  }

  createTool(formData: any) {
    return this.http.post(`${this.djangoURL}/create-tool`, formData, this.requestOptions);
  }

  editTools(formData: any) {
    return this.http.put(`${this.djangoURL}/edit-tools`, formData, this.requestOptions);
  }

  deleteTool(formData: any) {
    return this.http.put(`${this.djangoURL}/delete-tool`, formData, this.requestOptions);
  }

  getOperators(active: boolean) {
    return this.http.put(`${this.djangoURL}/get-operators`, active, this.requestOptions);
  }

  createOperator(formData: any) {
    return this.http.post(`${this.djangoURL}/create-operator`, formData, this.requestOptions);
  }

  editOperators(formData: any) {
    return this.http.put(`${this.djangoURL}/edit-operators`, formData, this.requestOptions);
  }

  deleteOperator(formData: any) {
    return this.http.put(`${this.djangoURL}/delete-operator`, formData, this.requestOptions);
  }

  addQualification(formData: any) {
    return this.http.post(`${this.djangoURL}/add-qualification`, formData, this.requestOptions);
  }

  deleteQualification(index: number) {
    return this.http.post(`${this.djangoURL}/delete-qualification`, index, this.requestOptions);
  }

  getGlobals() {

    let _locale = null;
    let _timezone = null;
    let _type = null;

    // `defaultView` exists in the SSR (domino) window too, but without
    // `localStorage` — guard the storage itself so prerendering skips it (B1).
    if (this._doc.defaultView?.localStorage) {
      _locale = this._doc.defaultView.localStorage.getItem('locale');
      _timezone = this._doc.defaultView.localStorage.getItem('timezone');
      _type = this._doc.defaultView.localStorage.getItem('type');
    }

    if (typeof _locale === 'string') { this.locale = _locale; }
    if (typeof _timezone === 'string') { this.timezone = _timezone; }
    if (typeof _type === 'string') { this.type = _type; }

    return [this.locale, this.timezone, this.type];
  }

  getActiveResources() {
    return this.http.get(`${this.djangoURL}/get-active-resources`, this.requestOptions);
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

  // Convert boolean array to integer  
  boolArrayToInt(boolArray: boolean[]): number {
    // 53-bit limit applies
    // do not use any bitwise operators here due to 32-bit limit
    if (!boolArray.length) { return 0 }    
    let bitArray: number[] = boolArray.map(element => +element);
    let result : number = parseInt(bitArray.toString().replace(/,/g, ''),2);
    return +result;
  } 

  intToBoolArray(int: number): boolean[] { return int.toString(2).split('').map(x => x === '1'); }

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

  convertAndFormatFromUTCDateTime(input: string, locale: string, timezone: string) { // for read-only dates
    if (!input) { return ''; }
    
    const localDate = new Date(`${input}:00.000Z`);
    return localDate.toLocaleString(locale, { timeZone: timezone, day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' });
  }
}
