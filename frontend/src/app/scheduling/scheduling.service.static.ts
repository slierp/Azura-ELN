import { Injectable, Inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../app.environment';
import { DOCUMENT } from '@angular/common';
import { AppService } from '../app.service';
import { SchedulingServiceCore } from './scheduling.service.core';
import { Observable } from 'rxjs';
import { RecurringAutomaticUpdate } from './models/automatic-update.model';

@Injectable({
  providedIn: 'root'
})
export class SchedulingService extends SchedulingServiceCore {

  constructor(
    private _appService: AppService,
    private _http: HttpClient,      
    @Inject(DOCUMENT) private __doc: Document,
  ) { super(_appService,_http,__doc); }

  staticResponse<T = Object>(response: object): Observable<T> {
    return new Observable((subscriber) => {setTimeout(()=>{subscriber.next(response as T);subscriber.complete();}, 300);});    
  }

  staticResponse200<T = Object>(): Observable<T> {
    const response = {"code": 200, "status":"success"};
    return this.staticResponse<T>(response);  
  }

  override getScheduleCreationSettings() {
    const response = {"settings":{"id":1,"start_time":"08:00","end_time":"18:00","week_days":127,"schedule_duration":14,"last_update":"1990-01-01T03:00","schedule_start_now":true,"schedule_start":"1990-01-01T19:00","strict_prioritization":false,"business_block":true,"replace_existing":true},"headers":[{"prefix":"A","id":"876c0966-cc75-44a0-9652-9d74894c7561","code":1,"name":"root","activation_date":"1990-01-01T18:28","priority":1}],"priority_list":["876c0966-cc75-44a0-9652-9d74894c7561"]}    
    return this.staticResponse(response);
  }

  override editSchedulePriorityList(formData: any) {
    return this.staticResponse200();
  }

  override createSchedule(formData: any) {
    return this.staticResponse200();
  }

  override clearSchedule(formData: any) {
    return this.staticResponse200();
  }

  override stopSignalScheduling() {
    return this.staticResponse200();
  }

  override editItem(formData: any) {
    return this.staticResponse200();
  }

  override deleteItem(formData: any) {
    return this.staticResponse200();
  }

  override addItem(formData: any) {
    const response = {"prefix":"A","code":1,"name":"root","start":formData.start,"stop":formData.stop,"id":4950,"user_id":"d8218701-6af6-435c-abb5-4f6c5502b874","user_booking":formData.user_booking,"object_id":"b7f2f3c0-1475-4193-93dc-5da9631f90d3","object_type":formData.object_type,"block":false,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":formData.previous_id}
    return this.staticResponse(response);
  }

  override getRecurringUpdate(): Observable<RecurringAutomaticUpdate> {
    const response = {"update_time":"03:00","week_days":127,"include_ongoing":false,"clear_all":false,"clear_old":14,"enable":true}
    return this.staticResponse(response);
  }

  override editRecurringUpdate(formData: any) {
    return this.staticResponse200();
  }

  override updateSchedule(formData: any) {
    return this.staticResponse200();
  }

  override getScheduleData() {
    const dateandtime = new Date().toString();
    const date = new Date().toISOString().split('T')[0];
    const schedule = {"settings":{"id":1,"start_time":"08:00","end_time":"18:00","week_days":127,"schedule_duration":14,"last_update":date+"T03:00","schedule_start_now":true,"schedule_start":date+"T03:00","strict_prioritization":false,"business_block":true,"replace_existing":true},"time":dateandtime,"items":[{"step_id":15,"prefix":"A","code":1,"name":"root","start":date+"T07:00","stop":date+"T09:30","id":4941,"user_id":null,"user_booking":false,"object_id":"7d3d8ee5-60b4-4fbb-ba0c-ae386808e372","object_type":0,"block":false,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":0},{"step_id":16,"prefix":"A","code":1,"name":"root","start":date+"T10:30","stop":date+"T11:45","id":4942,"user_id":null,"user_booking":false,"object_id":"c68967d8-594e-4fba-ad2f-4b2fd025f546","object_type":0,"block":false,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":2},{"step_id":17,"prefix":"A","code":1,"name":"root","start":date+"T11:00","stop":date+"T12:15","id":4943,"user_id":null,"user_booking":false,"object_id":"fceff463-2cd1-4f8f-bc2d-0fc09b3b115a","object_type":0,"block":false,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":3},{"step_id":18,"prefix":"A","code":1,"name":"root","start":date+"T11:45","stop":date+"T13:15","id":4944,"user_id":null,"user_booking":false,"object_id":"c68967d8-594e-4fba-ad2f-4b2fd025f546","object_type":0,"block":false,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":4},{"step_id":15,"prefix":"A","code":1,"name":"root","start":date+"T07:00","stop":date+"T09:30","id":4945,"user_id":null,"user_booking":false,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","object_type":1,"block":false,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":0},{"step_id":16,"prefix":"A","code":1,"name":"root","start":date+"T10:30","stop":date+"T11:45","id":4946,"user_id":null,"user_booking":false,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","object_type":1,"block":false,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":2},{"step_id":17,"prefix":"A","code":1,"name":"root","start":date+"T11:00","stop":date+"T12:15","id":4947,"user_id":null,"user_booking":false,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","object_type":1,"block":false,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":3},{"step_id":18,"prefix":"A","code":1,"name":"root","start":date+"T11:45","stop":date+"T13:15","id":4948,"user_id":null,"user_booking":false,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","object_type":1,"block":false,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":4},{"step_id":13,"prefix":"A","code":1,"name":"root","start":date+"T09:30","stop":date+"T10:30","id":629,"user_id":null,"user_booking":false,"object_type":2,"header_id":"876c0966-cc75-44a0-9652-9d74894c7561","previous_id":1}],"tools":[{"id":"c68967d8-594e-4fba-ad2f-4b2fd025f546","start_time":"00:00","end_time":"00:00","name":"Batch clean 1","previous_id":0,"active":true,"specification":"Batch cleaning tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"fceff463-2cd1-4f8f-bc2d-0fc09b3b115a","start_time":"00:00","end_time":"00:00","name":"Batch clean 2","previous_id":0,"active":true,"specification":"Batch cleaning tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"b7f2f3c0-1475-4193-93dc-5da9631f90d3","start_time":"00:00","end_time":"00:00","name":"Batch texture 1","previous_id":0,"active":true,"specification":"Batch texturing tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"7d3d8ee5-60b4-4fbb-ba0c-ae386808e372","start_time":"00:00","end_time":"00:00","name":"Batch texture 2","previous_id":0,"active":true,"specification":"Batch texturing tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"21bdb02c-3c87-4a2a-8e28-d1def967df07","start_time":"00:00","end_time":"00:00","name":"Diffusion Boron","previous_id":0,"active":true,"specification":"Boron diffusion furnace","availability_set":false,"week_days":127,"object_type":0,"area":"Furnace lab"},{"id":"5cbb154e-3a60-4d3e-a269-b6a72170305a","start_time":"00:00","end_time":"00:00","name":"Diffusion Phos","previous_id":0,"active":true,"specification":"Phosphorus diffusion furnace","availability_set":false,"week_days":127,"object_type":0,"area":"Furnace lab"}],"operators":[{"id":"d303b92b-5995-4d1a-933f-60114f52dd91","start_time":"08:00","end_time":"16:00","name":"Operator 1","previous_id":0,"active":true,"specification":"Operator description","availability_set":true,"week_days":127,"object_type":1,"area":""},{"id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","start_time":"12:00","end_time":"20:00","name":"Operator 2","previous_id":0,"active":true,"specification":"Operator description","availability_set":true,"week_days":127,"object_type":1,"area":""}]};
    return this.staticResponse(schedule);
  }
  
  override getEventLogData(formData: any) {
    const response = {"data":[{"id":2,"last_event":"1990-01-01T03:00","schedule_start":"1990-01-01T03:15","start_time":"08:00","end_time":"18:00","run_time":"00:00:01.007919","runsheets":"[1]","week_days":127,"schedule_duration":14,"schedule_start_now":true,"strict_prioritization":false,"business_block":true,"message":""},{"id":1,"last_event":"1990-01-01T03:00","schedule_start":"1990-01-01T00:00","start_time":"00:00","end_time":"00:00","run_time":"00:00:00","runsheets":null,"week_days":0,"schedule_duration":1,"schedule_start_now":true,"strict_prioritization":false,"business_block":true,"message":"Started"}],"num_pages":1}    
    return this.staticResponse(response);
  }

  override clearEventLogData() {
    return this.staticResponse200();
  }  
  
}
