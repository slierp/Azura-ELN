import { Injectable, Inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { DOCUMENT } from '@angular/common';
import { AppService } from '../app.service';
import { SharedServiceCore } from './shared.service.core';
import { Observable } from 'rxjs';
import { Globals } from './models/globals.model';
import { UserProfile } from './models/user_profile.model';
import { Profile } from './models/profile.model';
import { Message } from './models/message.model';
import { BackupState, BackupStatus } from './models/backup.model';

@Injectable({
  providedIn: 'root'
})
export class SharedService extends SharedServiceCore{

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

  override getUserProfile(): Observable<UserProfile> {
    const response = {"name":"root","first_name":"","last_name":"","last_login":"1990-01-01T00:00","profile_picture":null,"is_staff":true,"is_superuser":true,"restrict_access":false,"runsheet_access":0}
    return this.staticResponse(response);
  }

  override editUserProfile(formData: any): Observable<UserProfile> {
    return this.staticResponse200();
  }

  override getAllProfiles(): Observable<Profile[]> {
    const response = [{"id":"d8218701-6af6-435c-abb5-4f6c5502b874","name":"root","email":"info@azura-eln.com","last_login":"1990-01-01T00:00","is_superuser":true,"is_staff":true,"is_active":true,"date_joined":"1990-01-01T00:00","first_name":"","last_name":"","username":"info@azura-eln.com","email_verified":true,"restrict_access":false,"runsheet_access":0}];
    return this.staticResponse(response);
  }

  override getAllActiveProfiles(): Observable<Profile[]> {
    const response = [{"name":"root","first_name":"","last_name":"","date_joined":"1990-01-01T00:00","profile_picture":null}];    
    return this.staticResponse(response);
  }

  override editProfile(formData: any): Observable<Profile[]> {
    return this.staticResponse200();
  }

  override deleteProfile(profile: Profile): Observable<Profile[]> {
    return this.staticResponse200();
  }

  override getGlobalsBackend(): Observable<Globals> {
    const response = new Globals();
    return new Observable((subscriber) => {setTimeout(()=>{subscriber.next(response);subscriber.complete();}, 300);}); 
  }

  override editGlobals(formData: any): Observable<Globals> {
    return this.staticResponse200();
  }

  override testEmail(formData: any) {
    return this.staticResponse200();
  }

  override adminPasswordResetRequest(formData: any) {
    return this.staticResponse200();
  }

  override sendMessage(formData: any): Observable<Message> {
    return this.staticResponse200();
  }

  override getMessages(): Observable<Message[]> {
    return this.staticResponse([]);
  }

  override deleteMessage(index: number): Observable<Message[]> {
    return this.staticResponse200();
  }
  
  override editProfilePicture(formData: any): Observable<UserProfile> {
    return this.staticResponse200();
  }

  override deleteProfilePicture(): Observable<UserProfile> {
    return this.staticResponse200();
  } 

  override getUtilizationReport(formData: any): Observable<string> {
    const response = ["Experiment sheet,Category,Recipe,Equipment utilization,Operator utilization,Duration,Title,Owner,Budget code,Sample amount\r\nA49,P diffusion,120 Ohm,True,False,0 days 00:01:33.439373,Example title,root,123456789,1071\r\nA48,Cleaning,SC1+2 clean,True,True,0 days 00:03:05.341581,Example title,root,123456789,785\r\n"];
    return this.staticResponse(response);
  }

  override getBackupStatus(backup_type: string = 'profiles'): Observable<BackupStatus> {
    const response = {"internal":{"last_update":"1990-01-01T00:00"},"external":{"last_update":"1990-01-01T00:00"}}    
    return this.staticResponse(response);
  }

  override createInternalBackup(backup_type: string = 'profiles'): Observable<BackupState> {
    return this.staticResponse200();
  }

  override createExternalBackup(backup_type: string = 'profiles'): Observable<BackupState> {
    return this.staticResponse200();
  }

  override uploadExternalBackup(backup_type: string = 'profiles', formData: any): Observable<BackupState> {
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