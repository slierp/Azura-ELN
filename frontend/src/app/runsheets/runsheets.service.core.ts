import { Injectable, Output, EventEmitter, inject } from '@angular/core';
//import { filemimetypes } from '../app.filemimetypes';

import { AppService } from '../app.service';
import { API_CLIENT } from '../core/api-client';
import { FormPayload } from '../core/api-types';
import { UserProfile } from '../shared/models/user_profile.model';
import { Observable } from 'rxjs';

@Injectable({
  providedIn: 'root'
})
export class RunsheetsServiceCore {

  private api = inject(API_CLIENT);
  //filemimetypes = filemimetypes;

  @Output() onGroupsChange = new EventEmitter<string>();
  @Output() onStepsChange = new EventEmitter<string>();  
  @Output() onCSVExport = new EventEmitter<boolean>(); 

  constructor(
    private appService: AppService,
  ) { }

  getDevMode() {
    return(this.appService.getDevMode())
  }

  createHeader(formData: FormPayload) {
    return this.api.put('/create-header', formData);
  }

  createRandomHeaders(input: number) {
    return this.api.put('/create-random-headers', input);
  }

  getHeaders(formData: FormPayload) {
    return this.api.put('/get-headers', formData);
  }

  editHeader(formData: FormPayload) {
    return this.api.post('/edit-header', formData);
  }

  reassignHeader(formData: FormPayload) {
    return this.api.post('/reassign-header', formData);
  }

  deleteHeader(formData: FormPayload) {
    return this.api.post('/delete-header', formData);
  }

  addGroup(formData: FormPayload) {
    return this.api.post('/add-group', formData);
  }

  editGroups(groupsData: FormPayload[]) {
    return this.api.put('/edit-groups', groupsData);
  }

  // The callers pass the group **id** (a number), not a form dict.
  deleteGroup(groupId: number) {
    return this.api.post('/delete-group', groupId);
  }

  addStep(formData: FormPayload) {
    return this.api.post('/add-step', formData);
  }

  editStep(formData: FormPayload) {
    return this.api.post('/edit-step', formData);
  }

  deleteStep(stepId: number) {
    return this.api.post('/delete-step', stepId);
  }

  // Callers pass `[stepId, moveBy]` — a positional pair, not a dict.
  moveStep(movement: [number, number]) {
    return this.api.post('/move-step', movement);
  }

  startstopStep(stepId: number) {
    return this.api.post('/startstop-step', stepId);
  }

  cancelStartStep(stepId: number) {
    return this.api.post('/cancelstart-step', stepId);
  }

  addNote(formData: FormPayload) {
    return this.api.post('/add-note', formData);
  }

  deleteNote(formData: FormPayload) {
    return this.api.post('/delete-note', formData);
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
    return this.api.put('/get-runsheet-data', headerId);
  }

  getUserProfile(): Observable<UserProfile> {
    return this.api.get<UserProfile>('/user_profile');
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
