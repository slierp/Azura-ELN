import { Injectable, Output, EventEmitter, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { API_CLIENT } from '../core/api-client';
import { FormPayload } from '../core/api-types';
import { RecurringAutomaticUpdate } from './models/automatic-update.model';

@Injectable({
  providedIn: 'root'
})
export class SchedulingServiceCore {

  private api = inject(API_CLIENT);

  @Output() onMasterRefresh = new EventEmitter();
  @Output() onItemsChange = new EventEmitter<string>();
  @Output() onViewPortChange = new EventEmitter<string>();
  @Output() onRowLeftStyleChange = new EventEmitter<string>();

  getScheduleCreationSettings() {
    return this.api.get('/get-schedule-creation-settings');
  }

  editSchedulePriorityList(formData: FormPayload) {
    return this.api.put('/edit-priority-list', formData);
  }

  createSchedule(formData: FormPayload) {
    return this.api.put('/create-schedule', formData);
  }

  clearSchedule(formData: FormPayload) {
    return this.api.put('/clear-schedule', formData);
  }

  stopSignalScheduling() {
    return this.api.get('/stop-signal-scheduling');
  }

  editItem(formData: FormPayload) {
    return this.api.post('/edit-schedule-item', formData);
  }

  deleteItem(formData: FormPayload) {
    return this.api.post('/delete-schedule-item', formData);
  }

  addItem(formData: FormPayload) {
    return this.api.post('/add-schedule-item', formData);
  }

  getRecurringUpdate(): Observable<RecurringAutomaticUpdate> {
    return this.api.get<RecurringAutomaticUpdate>('/get-recurring-update');
  }

  editRecurringUpdate(formData: FormPayload) {
    return this.api.put('/edit-recurring-update', formData);
  }

  updateSchedule(formData: FormPayload) {
    return this.api.put('/update-schedule', formData);
  }

  getScheduleData() {
    return this.api.get('/get-schedule-data');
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

  getEventLogData(formData: FormPayload) {
    return this.api.put('/get-event-log-data', formData);
  }

  clearEventLogData() {
    return this.api.get('/clear-event-log-data');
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
