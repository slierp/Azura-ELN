import { Injectable, Inject, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

import { AppService } from '../app.service';
import { FormPayload } from '../core/api-types';
import { Globals } from './models/globals.model';
import { Message } from './models/message.model';
import { Profile } from './models/profile.model';
import { UserProfile } from './models/user_profile.model';
import { BackupState, BackupStatus } from './models/backup.model';

@Injectable({
  providedIn: 'root'
})
export class SharedServiceCore {
  requestOptions = { withCredentials: true };
  django_url: string;


  constructor(
    private appService: AppService,
    private http: HttpClient,
    @Inject(DOCUMENT) private _doc: Document
  ) {
    this.django_url = this.appService.getBackendURL();
  }

  // Fetch user profile data from the backend
  getUserProfile(): Observable<UserProfile> {
    return this.http.get<UserProfile>(`${this.django_url}/user_profile`, this.requestOptions);
  }

  // Edit existing user profile with new data
  editUserProfile(formData: FormPayload): Observable<UserProfile> {
    return this.http.put<UserProfile>(`${this.django_url}/user_profile`, formData, this.requestOptions);
  }

  // Retrieve all profiles
  getAllProfiles(): Observable<Profile[]> {
    return this.http.get<Profile[]>(`${this.django_url}/get-profiles`, this.requestOptions);
  }

  // Get only active profiles
  getAllActiveProfiles(): Observable<Profile[]> {
    return this.http.get<Profile[]>(`${this.django_url}/get-active-profiles`, this.requestOptions);
  }

  // Edit a specific profile
  editProfile(formData: FormPayload): Observable<Profile[]> {
    return this.http.put<Profile[]>(`${this.django_url}/edit-profile`, formData, this.requestOptions);
  }

  // Delete a profile. NOTE (cluster G): callers pass the whole profile object
  // (`this.profiles[this.profile_index]`), not an index — the old `index: number`
  // parameter only compiled because `profiles` was `any[]`.
  deleteProfile(profile: Profile): Observable<Profile[]> {
    return this.http.put<Profile[]>(`${this.django_url}/delete-profile`, profile, this.requestOptions);
  }

  // Retrieve globals from backend; not local storage
  getGlobalsBackend(): Observable<Globals> {
    return this.http.get<Globals>(`${this.django_url}/get-globals`, this.requestOptions);
  }

  // Edit global settings
  editGlobals(formData: FormPayload): Observable<Globals> {
    return this.http.put<Globals>(`${this.django_url}/edit-globals`, formData, this.requestOptions);
  }

  // Test email functionality with provided form data
  testEmail(formData: FormPayload): Observable<unknown> {
    return this.http.post<unknown>(`${this.django_url}/test-email`, formData, this.requestOptions);
  }

  // Request admin password reset
  adminPasswordResetRequest(formData: FormPayload): Observable<unknown> {
    return this.http.put<unknown>(`${this.django_url}/admin-reset-request`, formData, this.requestOptions);
  }

  // Send a message using form data
  sendMessage(formData: FormPayload): Observable<Message> {
    return this.http.post<Message>(`${this.django_url}/send-message`, formData, this.requestOptions);
  }

  // Retrieve all messages
  getMessages(): Observable<Message[]> {
    return this.http.get<Message[]>(`${this.django_url}/get-messages`, this.requestOptions);
  }

  // Delete a message by index
  deleteMessage(index: number): Observable<Message[]> {
    return this.http.put<Message[]>(`${this.django_url}/delete-message`, index, this.requestOptions);
  }

  // Edit profile picture using form data
  editProfilePicture(formData: FormData): Observable<UserProfile> {
    return this.http.put<UserProfile>(`${this.django_url}/edit-profile-picture`, formData, this.requestOptions);
  }

  // Delete the current profile picture
  deleteProfilePicture(): Observable<UserProfile> {
    return this.http.delete<UserProfile>(`${this.django_url}/delete-profile-picture`, this.requestOptions);
  }

  // Get utilization report data with form data. The backend answers a CSV
  // document — the data-reporting page wraps it in a Blob for download.
  getUtilizationReport(formData: FormPayload): Observable<string> {
    return this.http.put<string>(`${this.django_url}/get-utilization-data`, formData, this.requestOptions);
  }

  // Retrieve backup status for a specific type (default is 'profiles')
  getBackupStatus(backup_type: string = 'profiles'): Observable<BackupStatus> {
    return this.http.get<BackupStatus>(`${this.django_url}/get-${backup_type}-backup-status`, this.requestOptions);
  }

  // Create an internal backup for a specific type
  createInternalBackup(backup_type: string = 'profiles'): Observable<BackupState> {
    return this.http.get<BackupState>(`${this.django_url}/create-${backup_type}-internal-backup`, this.requestOptions);
  }

  // Create an external backup for a specific type
  createExternalBackup(backup_type: string = 'profiles'): Observable<BackupState> {
    return this.http.get<BackupState>(`${this.django_url}/create-${backup_type}-external-backup`, this.requestOptions);
  }

  // Upload an external backup with form data
  uploadExternalBackup(backup_type: string = 'profiles', formData: FormData): Observable<BackupState> {
    return this.http.put<BackupState>(`${this.django_url}/upload-${backup_type}-external-backup`, formData, this.requestOptions);
  }

  // Download an external backup by opening it in a new tab
  downloadExternalBackup(download_url: string) {
    if (this._doc.defaultView) { this._doc.defaultView.open(this.django_url + download_url, '_blank'); }
  }

  // Restore a backup. NOTE (cluster G): callers pass the internal/external
  // **boolean**, not a form dict — the old untyped parameter hid that.
  restoreBackup(backup_type: string = 'profiles', restore_internal: boolean): Observable<unknown> {
    return this.http.put<unknown>(`${this.django_url}/restore-${backup_type}-backup`, restore_internal, this.requestOptions);
  }

  // Get event log data for a specific backup type
  getEventLogData(backup_type: string = 'profiles'): Observable<unknown> {
    return this.http.get<unknown>(`${this.django_url}/get-${backup_type}-backup-event-log-data`, this.requestOptions);
  }

  // Clear event log data for a specific backup type
  clearEventLogData(backup_type: string = 'profiles'): Observable<unknown> {
    return this.http.get<unknown>(`${this.django_url}/clear-${backup_type}-backup-event-log-data`, this.requestOptions);
  }

  // Resend verification token
  resendToken(): Observable<unknown> {
    return this.http.get<unknown>(`${this.django_url}/resend-token`, this.requestOptions);
  }

  // Register a new admin with form data
  adminRegister(formData: FormPayload): Observable<unknown> {
    return this.http.put<unknown>(`${this.django_url}/admin-register`, formData, this.requestOptions);
  }

  // Convert integer to boolean array
  // Get the backend URL
  getBackendURL() {
    return this.appService.getBackendURL();
  }

  // Navigate to a given URL
  goToLink(url: string) {
    return this.appService.goToLink(url);
  }
}