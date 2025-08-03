import { Injectable, Output, EventEmitter, Inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../app.environment';
//import { filemimetypes } from '../app.filemimetypes';
import { DOCUMENT } from '@angular/common';
import { AppService } from '../app.service';
import { RunsheetsServiceCore } from './runsheets.service.core';
import { Observable } from 'rxjs';

@Injectable({
  providedIn: 'root'
})
export class RunsheetsService extends RunsheetsServiceCore {

  runsheets = {"data":[{"prefix":"A","title":"Example 1: Texture and clean","code":1,"name":"root","state":1,"last_update":"1990-01-01T06:31"}],"num_pages":1};
  header = {"prefix":"A","title":"Example 1: Texture and clean","id":"876c0966-cc75-44a0-9652-9d74894c7561","code":1,"name":"root","created":"1990-01-01T15:26","activation_date":"1990-01-01T06:31","last_update":"1990-01-01T18:05","earliest_date":"1990-01-01T16:00","completion_date":"1990-01-01T16:00","budget_code":"1234567890","involved":"","state":1,"priority":1,"description":"Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat. Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur. Excepteur sint occaecat cupidatat non proident, sunt in culpa qui officia deserunt mollit anim id est laborum.","filenames":"[]"};
  runsheet = {"header":{"prefix":"A","title":"Example 1: Texture and clean","id":"876c0966-cc75-44a0-9652-9d74894c7561","code":1,"name":"root","created":"1990-01-01T15:26","activation_date":"1990-01-01T06:31","last_update":"1990-01-01T18:05","earliest_date":"1990-01-01T16:00","completion_date":"1990-01-01T16:00","budget_code":"1234567890","involved":"","state":1,"priority":1,"description":"Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat. Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur. Excepteur sint occaecat cupidatat non proident, sunt in culpa qui officia deserunt mollit anim id est laborum.","filenames":"[]"},"groups":[{"id":14,"label":"A","header_id":"876c0966-cc75-44a0-9652-9d74894c7561","description":"","sample_type":"As-cut","size":200,"prefix":"A"},{"id":15,"label":"B","header_id":"876c0966-cc75-44a0-9652-9d74894c7561","description":"","sample_type":"As-cut","size":150,"prefix":"A"},{"id":16,"label":"C","header_id":"876c0966-cc75-44a0-9652-9d74894c7561","description":"","sample_type":"As-cut","size":300,"prefix":"A"},{"id":17,"label":"D","header_id":"876c0966-cc75-44a0-9652-9d74894c7561","description":"","sample_type":"As-cut","size":100,"prefix":"A"}],"steps":[{"id":15,"start":"1990-01-01T00:00","stop":"1990-01-01T00:00","previous_id":0,"process_category":"Texturing","process_recipe":"Random pyramid","tool":true,"tool_needed":true,"operator":true,"operator_needed":true,"groups":true,"selection_method":1,"selected_groups":15,"operator_start":"","operator_stop":"","notes":null,"time_fixed":"01:00:00","time_per_batch":"00:15:00","time":true,"time_delta":"00:30:00","time_delta_sign":false,"batch_size":100,"customization":true,"customization_needed":true,"custom_settings":"[{\"parameter\":\"Etch\",\"value\":5,\"unit\":\"µm\",\"active\":true}]","same_day_needed":true,"dependency":true,"dependency_needed":false,"chain":true,"chain_needed":false,"stop_groups":null,"prefix":"A","protocol":"","header_id":"876c0966-cc75-44a0-9652-9d74894c7561"},{"id":13,"start":"1990-01-01T00:00","stop":"1990-01-01T00:00","previous_id":1,"process_category":"Wait | pause","process_recipe":"Wait 1h","tool":false,"tool_needed":false,"operator":false,"operator_needed":false,"groups":false,"selection_method":0,"selected_groups":0,"operator_start":"","operator_stop":"","notes":null,"time_fixed":"01:00:00","time_per_batch":"00:00:00","time":false,"time_delta":"00:00:00","time_delta_sign":true,"batch_size":1,"customization":false,"customization_needed":false,"custom_settings":null,"same_day_needed":true,"dependency":false,"dependency_needed":false,"chain":false,"chain_needed":false,"stop_groups":null,"prefix":"A","protocol":"","header_id":"876c0966-cc75-44a0-9652-9d74894c7561"},{"id":16,"start":"1990-01-01T00:00","stop":"1990-01-01T00:00","previous_id":2,"process_category":"Cleaning","process_recipe":"SC1 clean","tool":true,"tool_needed":true,"operator":true,"operator_needed":true,"groups":true,"selection_method":5,"selected_groups":1,"operator_start":"","operator_stop":"","notes":null,"time_fixed":"01:00:00","time_per_batch":"00:05:00","time":true,"time_delta":"00:00:00","time_delta_sign":true,"batch_size":100,"customization":true,"customization_needed":true,"custom_settings":"[{\"parameter\":\"Temp\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"dependency":true,"dependency_needed":true,"chain":true,"chain_needed":false,"stop_groups":null,"prefix":"A","protocol":"","header_id":"876c0966-cc75-44a0-9652-9d74894c7561"},{"id":17,"start":"1990-01-01T00:00","stop":"1990-01-01T00:00","previous_id":3,"process_category":"Cleaning","process_recipe":"SC2 clean","tool":true,"tool_needed":true,"operator":true,"operator_needed":true,"groups":true,"selection_method":5,"selected_groups":2,"operator_start":"","operator_stop":"","notes":null,"time_fixed":"01:00:00","time_per_batch":"00:05:00","time":true,"time_delta":"00:00:00","time_delta_sign":true,"batch_size":100,"customization":true,"customization_needed":true,"custom_settings":"[{\"parameter\":\"Temp\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"dependency":true,"dependency_needed":true,"chain":true,"chain_needed":false,"stop_groups":null,"prefix":"A","protocol":"","header_id":"876c0966-cc75-44a0-9652-9d74894c7561"},{"id":18,"start":"1990-01-01T00:00","stop":"1990-01-01T00:00","previous_id":4,"process_category":"Cleaning","process_recipe":"SC1+2 clean","tool":true,"tool_needed":true,"operator":true,"operator_needed":true,"groups":true,"selection_method":5,"selected_groups":12,"operator_start":"","operator_stop":"","notes":null,"time_fixed":"01:00:00","time_per_batch":"00:05:00","time":true,"time_delta":"00:00:00","time_delta_sign":true,"batch_size":100,"customization":true,"customization_needed":true,"custom_settings":"[{\"parameter\":\"Temp SC1\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"Temp SC2\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"dependency":true,"dependency_needed":true,"chain":true,"chain_needed":false,"stop_groups":null,"prefix":"A","protocol":"","header_id":"876c0966-cc75-44a0-9652-9d74894c7561"}],"categories":[{"id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d","previous_id":0,"name":"HF etch","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"41dc9563-d53b-4268-b0ff-631262111219","previous_id":0,"name":"B diffusion","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"7f84dd08-9f5b-46b5-8f76-8eed249a89c2"},{"id":"604c4639-ed2d-4cb9-8a94-de43caded1aa","previous_id":0,"name":"Cleaning","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654","previous_id":0,"name":"Wait | pause","active":true,"operator":false,"tool":false,"groups":false,"dependency":false,"time":false,"chain":false,"restrict_access":false,"runsheet_access":0,"parent_id":null},{"id":"7f84dd08-9f5b-46b5-8f76-8eed249a89c2","previous_id":0,"name":"Diffusion","active":true,"operator":false,"tool":false,"groups":false,"dependency":false,"time":false,"chain":false,"restrict_access":false,"runsheet_access":0,"parent_id":null},{"id":"83116733-6b86-4906-9360-e7bb37773eb6","previous_id":0,"name":"Wet chemical","active":true,"operator":false,"tool":false,"groups":false,"dependency":false,"time":false,"chain":false,"restrict_access":false,"runsheet_access":0,"parent_id":null},{"id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019","previous_id":0,"name":"P diffusion","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"7f84dd08-9f5b-46b5-8f76-8eed249a89c2"},{"id":"b80fe518-f858-4319-befb-74ab150c2ca5","previous_id":0,"name":"Polishing","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"bf1fcd55-1f86-4374-a13d-3fbc11507838","previous_id":0,"name":"Texturing","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"}],"recipes":[{"id":7,"previous_id":0,"name":"Wait 1h","active":true,"time_fixed":"01:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":8,"previous_id":0,"name":"Wait 2h","active":true,"time_fixed":"02:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":9,"previous_id":0,"name":"Wait 4h","active":true,"time_fixed":"04:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":10,"previous_id":0,"name":"Pause","active":true,"time_fixed":"00:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":11,"previous_id":0,"name":"120 Ohm","active":true,"time_fixed":"00:30:00","time_per_batch":"03:00:00","batch_size":1000,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"41dc9563-d53b-4268-b0ff-631262111219"},{"id":12,"previous_id":0,"name":"120 Ohm","active":true,"time_fixed":"00:30:00","time_per_batch":"02:00:00","batch_size":1000,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019"},{"id":13,"previous_id":0,"name":"Native oxide","active":true,"time_fixed":"00:10:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":14,"previous_id":0,"name":"PSG removal","active":true,"time_fixed":"00:10:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":15,"previous_id":0,"name":"BSG removal","active":true,"time_fixed":"00:10:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":16,"previous_id":0,"name":"SC1 clean","active":true,"time_fixed":"01:00:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Temp\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":17,"previous_id":0,"name":"SC2 clean","active":true,"time_fixed":"01:00:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Temp\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":18,"previous_id":0,"name":"SC1+2 clean","active":true,"time_fixed":"01:00:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Temp SC1\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"Temp SC2\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":19,"previous_id":0,"name":"Random pyramid","active":true,"time_fixed":"01:00:00","time_per_batch":"00:15:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Etch\",\"value\":5,\"unit\":\"µm\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":20,"previous_id":0,"name":"Alkaline","active":true,"time_fixed":"01:00:00","time_per_batch":"00:30:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Etch\",\"value\":10,\"unit\":\"µm\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"}],"sampletypes":[{"id":"45c884f8-8d1a-4c9d-85a7-c23d610454ef","name":"As-cut","active":true,"unit":"wafer","specification":"M10","previous_id":0},{"id":"7dcfaff8-0c73-4e4f-b66b-11141e6817c1","name":"Textured","active":true,"unit":"wafer","specification":"M10","previous_id":0}]};

  constructor(
    private _appService: AppService,
    private _http: HttpClient,      
    @Inject(DOCUMENT) private __doc: Document,
  ) { super(_appService,_http,__doc); }

  staticResponse(response: object): Observable<Object> {
    return new Observable((subscriber) => {setTimeout(()=>{subscriber.next(response);subscriber.complete();}, 300);});    
  }

  staticResponse200(): Observable<Object> {
    const response = {"code": 200, "status":"success"};
    return this.staticResponse(response);  
  }

  staticResponseString(input: string): Observable<string>  {
    return new Observable((subscriber) => {setTimeout(()=>{subscriber.next(input);subscriber.complete();}, 300);}); 
  }  

  override createHeader(formData: any): Observable<string>  {
    return this.staticResponseString("1");
  }

  override createRandomHeaders(input: number) {
    return this.staticResponse200();
  }

  override getHeaders(formData: any) {
    return this.staticResponse(this.runsheets);
  }

  override editHeader(formData: any) { // allow toggle between draft and active mode
    const response = this.header;
    response.state = formData.state;
    return this.staticResponse(response);
  }

  override reassignHeader(formData: any) {
    return this.staticResponse200();
  }

  override deleteHeader(formData: any) {
    return this.staticResponse200();
  }

  override addGroup(formData: any) {    
    return this.staticResponse(this.runsheet.groups);
  }

  override editGroups(groupsData: any) {
    return this.staticResponse(this.runsheet.groups);
  }

  override deleteGroup(formData: any) {
    return this.staticResponse(this.runsheet.groups);
  }

  override addStep(formData: any) {
    return this.staticResponse(this.runsheet.steps);
  }

  override editStep(formData: any) {    
    const step = this.runsheet.steps.find(step => step.id === formData.id);
    if(step) return this.staticResponse(step);
    return this.staticResponse200();
  }

  override deleteStep(stepId: number) {
    return this.staticResponse(this.runsheet.steps);
  }

  override moveStep(formData: any) {
    return this.staticResponse(this.runsheet.steps);
  }

  override startstopStep(stepId: number) {
    return this.staticResponse(this.runsheet.steps);
  }

  override cancelStartStep(stepId: number) {
    return this.staticResponse(this.runsheet.steps);
  }

  override addNote(formData: any): Observable<string>  {
    const response = `[{\"name\": \"root\", \"user_id\": \"d8218701-6af6-435c-abb5-4f6c5502b874\", \"text\": \"${formData.note_text}\"}]`  
    return this.staticResponseString(response);
  }

  override deleteNote(formData: any): Observable<string>  {
    return this.staticResponseString("[]");
  }

  override getGlobals() {
    return ['en-GB', 'Europe/Amsterdam', 'zGGBLDiKyy0bKce', 'http://192.168.0.1/'];
  }

  override getRunsheetData(headerId: number) {
    return this.staticResponse(this.runsheet);
  }

  override getUserProfile() {
    const response = {"name":"root","first_name":"","last_name":"","last_login":"1990-01-01T00:00","profile_picture":null,"is_staff":true,"is_superuser":true,"restrict_access":false,"runsheet_access":0}
    return this.staticResponse(response);
  }

}
