import { Injectable, Output, EventEmitter, Inject, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../app.environment';

import { AppService } from '../app.service';

@Injectable({
  providedIn: 'root'
})
export class SchedulingServiceCore {

  requestOptions = { withCredentials: true };

  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';
  type: string = environment.COOKIE_VALUE;

  djangoURL: string = '';

  @Output() onMasterRefresh = new EventEmitter();
  @Output() onItemsChange = new EventEmitter<string>();
  @Output() onViewPortChange = new EventEmitter<string>();
  @Output() onRowLeftStyleChange = new EventEmitter<string>();

  constructor(
    private appService: AppService,     
    private http: HttpClient,
    @Inject(DOCUMENT) private _doc: Document
  ) {
    this.djangoURL = this.appService.getBackendURL();
  }

  getScheduleCreationSettings() {
    return this.http.get(`${this.djangoURL}/get-schedule-creation-settings`, this.requestOptions);
  }

  editSchedulePriorityList(formData: any) {
    return this.http.put(`${this.djangoURL}/edit-priority-list`, formData, this.requestOptions);
  }

  createSchedule(formData: any) {
    return this.http.put(`${this.djangoURL}/create-schedule`, formData, this.requestOptions);
  }

  clearSchedule(formData: any) {
    return this.http.put(`${this.djangoURL}/clear-schedule`, formData, this.requestOptions);
  }

  stopSignalScheduling() {
    return this.http.get(`${this.djangoURL}/stop-signal-scheduling`, this.requestOptions);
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

  editItem(formData: any) {
    return this.http.post(`${this.djangoURL}/edit-schedule-item`, formData, this.requestOptions);
  }

  deleteItem(formData: any) {
    return this.http.post(`${this.djangoURL}/delete-schedule-item`, formData, this.requestOptions);
  }

  addItem(formData: any) {
    return this.http.post(`${this.djangoURL}/add-schedule-item`, formData, this.requestOptions);
  }

  getRecurringUpdate() {
    return this.http.get(`${this.djangoURL}/get-recurring-update`, this.requestOptions);
  }

  editRecurringUpdate(formData: any) {
    return this.http.put(`${this.djangoURL}/edit-recurring-update`, formData, this.requestOptions);
  }

  updateSchedule(formData: any) {
    return this.http.put(`${this.djangoURL}/update-schedule`, formData, this.requestOptions);
  }

  getScheduleData() {
    return this.http.get(`${this.djangoURL}/get-schedule-data`, this.requestOptions);
  }

  masterRefresh() {
    this.onMasterRefresh.emit();
  }

  itemsChange(items: any) {
    this.onItemsChange.emit(items);
  }

  viewportChange(viewport: any) {
    this.onViewPortChange.emit(viewport);
  }

  rowLeftChange(RowLeftStyle: string) {
    this.onRowLeftStyleChange.emit(RowLeftStyle);
  }

  getEventLogData(formData: any) {
    return this.http.put(`${this.djangoURL}/get-event-log-data`, formData, this.requestOptions);
  }

  clearEventLogData() {
    return this.http.get(`${this.djangoURL}/clear-event-log-data`, this.requestOptions);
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

  intToBoolArray(int: number) { return int.toString(2).split('').map(x => x === '1'); }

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

  limitDateTimeInputStartEnd(startDate: string, endDate: string): [string,string] {
    // Limit time changes to 15 min and end_time >= start_time
    if (!startDate || !endDate) return ['1990-01-01T00:00:00','1990-01-01T00:00:00'];

    const [dateStart,timeStart] = startDate.split("T");
    const [dateStop,timeStop] = endDate.split("T");
    const [hourStart, minStart] = timeStart.split(":").map(Number);
    let [hourStop, minStop] = timeStop.split(":").map(Number);   

    // Limit time changes to 15 min
    const newMinStart = (((minStart + 7.5) / 15 | 0) * 15) % 60;
    let newMinStop = (((minStop + 7.5) / 15 | 0) * 15) % 60;
    
    const newStartValue = `${dateStart}T${hourStart.toString().padStart(2, '0')}:${newMinStart.toString().padStart(2, '0')}:00`;
    let newStopValue = `${dateStop}T${hourStop.toString().padStart(2, '0')}:${newMinStop.toString().padStart(2, '0')}:00`;

    // limit end date to beyond start start
    if (Date.parse(newStopValue) < Date.parse(newStartValue)) newStopValue = newStartValue;
    return [newStartValue, newStopValue];   
  }  

  formatTime(input: string, locale: string) {
    if (!input) return '';
    const today = new Date().toISOString().split('T')[0];
    const localDate = new Date(`${today}T${input}:00.000`);
    return localDate.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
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

  convertToUTCTime(input: string, GMT_code: string) {
    if (!input) { return ''; }

    // need current date for proper time conversion (winter/summer time)
    const today = new Date().toISOString().split('T')[0];

    // convert to UTC time with ugly but necessary hack
    let timestring = new Date(`${today}T${input}`).toLocaleString("en-US"); // get string as input value
    let date = new Date(`${timestring} ${GMT_code}`); // input string with GMT code
    return `${date.getUTCHours().toString()}:${date.getUTCMinutes().toString()}`;
  }

  convertFromUTCDateTime(input: string, timezone: string): string { // convert timezone only
    if (!input) { return ''; }  
    return new Date(`${input}${this.createUTCstring(input)}`).toLocaleString('sv', { timeZone: timezone }).replace(' ', 'T');    
  }

  convertAndFormatFromUTCDateTime(input: string, locale: string, timezone: string) { // for read-only dates
    if (!input) { return ''; }
    
    const localDate = new Date(`${input}:00.000Z`);
    return localDate.toLocaleString(locale, { timeZone: timezone, day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  convertToUTCDateTime(input: string, timezone: string): string { // convert timezone only
    if (!input) { return ''; }

    // calculate time difference if date would be converted from UTC to frontend timezone
    const utc_datetime: Date = new Date(`${input}${this.createUTCstring(input)}`);
    let frontend_datetime: Date = new Date(this.convertFromUTCDateTime(input,timezone))
    const frontend_time_difference: number = frontend_datetime.valueOf() - utc_datetime.valueOf();    

    // apply time difference in reverse
    return new Date(new Date(input).valueOf() - frontend_time_difference).toISOString().split('.')[0]
  }  

  createUTCstring(date: string): string {
    // different string needed if seconds are included
    return (date.match(/:/g) || []).length === 2 ? '.000Z' : ':00.000Z';
  }  

  limitDateInput1hour(input: string) {
    // Limit date and time changes to full hours
    const [user_date, user_time] = input.split("T");
    return `${user_date}T${user_time.split(":")[0]}:00:00`;
  }

  limitTimeInput1hour(input: string) {
    // Limit time changes to full hours
    const [hour] = input.split(":").map(Number);
    return `${hour.toString().padStart(2, '0')}:00`;
  }
}
