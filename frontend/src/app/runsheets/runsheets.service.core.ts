import { Injectable, Output, EventEmitter, Inject, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';
//import { filemimetypes } from '../app.filemimetypes';

import { AppService } from '../app.service';
import { FormPayload } from '../core/api-types';
import { UserProfile } from '../shared/models/user_profile.model';
import { Observable } from 'rxjs';

@Injectable({
  providedIn: 'root'
})
export class RunsheetsServiceCore {

  requestOptions = { withCredentials: true };
  //filemimetypes = filemimetypes;


  @Output() onGroupsChange = new EventEmitter<string>();
  @Output() onStepsChange = new EventEmitter<string>();  
  @Output() onCSVExport = new EventEmitter<boolean>(); 

  djangoUrl: string = '';

  constructor(
    private appService: AppService,      
    private http: HttpClient,
    @Inject(DOCUMENT) private _doc: Document
  ) {
    this.djangoUrl = this.appService.getBackendURL();
  }

  getDevMode() {
    return(this.appService.getDevMode())
  }

  createHeader(formData: FormPayload) {
    return this.http.put(`${this.djangoUrl}/create-header`, formData, this.requestOptions);
  }

  createRandomHeaders(input: number) {
    return this.http.put(`${this.djangoUrl}/create-random-headers`, input, this.requestOptions);
  }

  getHeaders(formData: FormPayload) {
    return this.http.put(`${this.djangoUrl}/get-headers`, formData, this.requestOptions);
  }

  editHeader(formData: FormPayload) {
    return this.http.post(`${this.djangoUrl}/edit-header`, formData, this.requestOptions);
  }

  reassignHeader(formData: FormPayload) {
    return this.http.post(`${this.djangoUrl}/reassign-header`, formData, this.requestOptions);
  }

  deleteHeader(formData: FormPayload) {
    return this.http.post(`${this.djangoUrl}/delete-header`, formData, this.requestOptions);
  }

  addGroup(formData: FormPayload) {
    return this.http.post(`${this.djangoUrl}/add-group`, formData, this.requestOptions);
  }

  editGroups(groupsData: FormPayload[]) {
    return this.http.put(`${this.djangoUrl}/edit-groups`, groupsData, this.requestOptions);
  }

  // The callers pass the group **id** (a number), not a form dict.
  deleteGroup(groupId: number) {
    return this.http.post(`${this.djangoUrl}/delete-group`, groupId, this.requestOptions);
  }

  addStep(formData: FormPayload) {
    return this.http.post(`${this.djangoUrl}/add-step`, formData, this.requestOptions);
  }

  editStep(formData: FormPayload) {
    return this.http.post(`${this.djangoUrl}/edit-step`, formData, this.requestOptions);
  }

  deleteStep(stepId: number) {
    return this.http.post(`${this.djangoUrl}/delete-step`, stepId, this.requestOptions);
  }

  // Callers pass `[stepId, moveBy]` — a positional pair, not a dict.
  moveStep(movement: [number, number]) {
    return this.http.post(`${this.djangoUrl}/move-step`, movement, this.requestOptions);
  }

  startstopStep(stepId: number) {
    return this.http.post(`${this.djangoUrl}/startstop-step`, stepId, this.requestOptions);
  }

  cancelStartStep(stepId: number) {
    return this.http.post(`${this.djangoUrl}/cancelstart-step`, stepId, this.requestOptions);
  }

  addNote(formData: FormPayload) {
    return this.http.post(`${this.djangoUrl}/add-note`, formData, this.requestOptions);
  }

  deleteNote(formData: FormPayload) {
    return this.http.post(`${this.djangoUrl}/delete-note`, formData, this.requestOptions);
  }

  groupsChange(groups: any) {
    this.onGroupsChange.emit(groups);
  }

  stepsChange(steps: any) {
    this.onStepsChange.emit(steps);
  }

  csvExport() {
    this.onCSVExport.emit(true);
  }

  getRunsheetData(headerId: number) {
    return this.http.put(`${this.djangoUrl}/get-runsheet-data`, headerId, this.requestOptions);
  }

  getUserProfile(): Observable<UserProfile> {
    return this.http.get<UserProfile>(`${this.djangoUrl}/user_profile`, this.requestOptions);
  }

  formatDateTime(date: string, locale: string): string { // format date only
    if (!date) return '';
    const localDate = new Date(date);
    return localDate.toLocaleString(locale, { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  convertAndShortFormatFromUTCDateTime(date: string, locale: string, timezone: string) { // for read-only dates
    if (!date) return '';
    const localDate = new Date(date + ':00.000Z');
    return localDate.toLocaleString(locale, { timeZone: timezone, day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });    
  }

  convertFromUTCDateTime(date: string, timezone: string): string { // convert timezone only
    if (!date) return '';
    return new Date(date + this.createUTCstring(date)).toLocaleString('sv', { timeZone: timezone }).replace(' ', 'T');
  }

  convertToUTCDateTime(date: string, timezone: string): string { // convert timezone only
    if (!date) return '';

    // calculate time difference if date would be converted from UTC to frontend timezone
    const utc_datetime: Date = new Date(date + this.createUTCstring(date));
    let frontend_datetime: Date = new Date(this.convertFromUTCDateTime(date,timezone))
    const frontend_time_difference: number = frontend_datetime.valueOf() - utc_datetime.valueOf();    

    // apply time difference in reverse
    let datestring = new Date(new Date(date).valueOf() - frontend_time_difference).toISOString().split('.')[0]

    return datestring
  }

  createUTCstring(date: string): string {
    // different string needed if seconds are included
    return (date.match(/:/g) || []).length === 2 ? '.000Z' : ':00.000Z';    
  }

  limitTimeInputEarliestCompletion(earliest: string, completion: string): [string, string] {
    // Limit date and time changes to full hours and completion >= earliest
    // Only work in strings and not Date objects to avoid timezone conversion issues
    // HTML input only accepts strings also
    if (!earliest || !completion) return ['', ''];

    const new_earliest = earliest.split("T")[0] + 'T' + earliest.split("T")[1].split(":")[0] + ':00:00';
    const new_completion = completion.split("T")[0] + 'T' + completion.split("T")[1].split(":")[0] + ':00:00';

    if (Date.parse(new_earliest) > Date.parse(new_completion)) {
      return [new_earliest, new_earliest];
    }

    return [new_earliest, new_completion];
  }

  //findMimeType(input: string): string {
  //  const result = Object.keys(this.filemimetypes).find(key => this.filemimetypes[key as keyof typeof this.filemimetypes] === input);
  //  return result ?? 'text/plain';
  //}
}
