import { Injectable, Inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { DOCUMENT } from '@angular/common';
import { AppService } from '../app.service';
import { SharedServiceCore } from './shared.service.core';
import { Observable } from 'rxjs';
import { Globals } from './models/globals.model';

@Injectable({
  providedIn: 'root'
})
export class SharedService extends SharedServiceCore{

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

  override getUserProfile() {
    const response = {"name":"root","first_name":"","last_name":"","last_login":"1990-01-01T00:00","profile_picture":null,"is_staff":true,"is_superuser":true,"restrict_access":false,"runsheet_access":0}
    return this.staticResponse(response);
  }

  override editUserProfile(formData: any) {
    return this.staticResponse200();
  }

  override getAllProfiles() {
    const response = [{"id":"d8218701-6af6-435c-abb5-4f6c5502b874","name":"root","email":"info@azura-eln.com","last_login":"1990-01-01T00:00","is_superuser":true,"is_staff":true,"is_active":true,"date_joined":"1990-01-01T00:00","first_name":"","last_name":"","username":"info@azura-eln.com","email_verified":true,"restrict_access":false,"runsheet_access":0}];
    return this.staticResponse(response);
  }

  override getAllActiveProfiles() {
    const response = [{"name":"root","first_name":"","last_name":"","date_joined":"1990-01-01T00:00","profile_picture":null}];    
    return this.staticResponse(response);
  }

  override editProfile(formData: any) {
    return this.staticResponse200();
  }

  override deleteProfile(index: number) {
    return this.staticResponse200();
  }

  override getGlobals() {
    return ['en-GB', 'Europe/Amsterdam', 'zGGBLDiKyy0bKce'];
  }

  override getGlobalsBackend(): Observable<Globals> {
    const response = new Globals();
    return new Observable((subscriber) => {setTimeout(()=>{subscriber.next(response);subscriber.complete();}, 300);}); 
  }

  override editGlobals(formData: any) {
    return this.staticResponse200();
  }

  override testEmail(formData: any) {
    return this.staticResponse200();
  }

  override adminPasswordResetRequest(formData: any) {
    return this.staticResponse200();
  }

  override sendMessage(formData: any) {
    return this.staticResponse200();
  }

  override getMessages() {
    return this.staticResponse([]);
  }

  override deleteMessage(index: number) {
    return this.staticResponse200();
  }
  
  override editProfilePicture(formData: any) {
    return this.staticResponse200();
  }

  override deleteProfilePicture() {
    return this.staticResponse200();
  } 

  override getUtilizationReport(formData: any) {
    const response = ["Experiment sheet,Category,Recipe,Equipment utilization,Operator utilization,Duration,Title,Owner,Budget code,Sample amount\r\nA49,P diffusion,120 Ohm,True,False,0 days 00:01:33.439373,Example title,root,123456789,1071\r\nA48,Cleaning,SC1+2 clean,True,True,0 days 00:03:05.341581,Example title,root,123456789,785\r\n"];
    return this.staticResponse(response);
  }

  override getBackupStatus(backup_type: string = 'profiles') {
    const response = {"internal":{"last_update":"1990-01-01T00:00"},"external":{"last_update":"1990-01-01T00:00"}}    
    return this.staticResponse(response);
  }

  override createInternalBackup(backup_type: string = 'profiles') {
    return this.staticResponse200();
  }

  override createExternalBackup(backup_type: string = 'profiles') {
    return this.staticResponse200();
  }

  override uploadExternalBackup(backup_type: string = 'profiles', formData: any) {
    return this.staticResponse200();
  }

  override downloadExternalBackup(download_url: string) {
    return this.staticResponse200();
  }

  override restoreBackup(backup_type: string = 'profiles', formData: any) {
    return this.staticResponse200();
  }

  override getEventLogData(backup_type: string = 'profiles') {
    return this.staticResponse([]);
  }

  override clearEventLogData(backup_type: string = 'profiles') {
    return this.staticResponse200();
  }

  override resendToken() {
    return this.staticResponse200();
  }

  override adminRegister(formData: any) {
    return this.staticResponse200();
  }

}