import { Injectable, Inject, DOCUMENT, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { AppService } from '../app.service';
import { API_CLIENT } from '../core/api-client';
import { environment } from '../app.environment';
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
  private api = inject(API_CLIENT);

  constructor(
    private appService: AppService,
    @Inject(DOCUMENT) private _doc: Document
  ) { }

  // Fetch user profile data from the backend
  getUserProfile(): Observable<UserProfile> {
    return this.api.get<UserProfile>('/user_profile');
  }

  // Edit existing user profile with new data
  editUserProfile(formData: FormPayload): Observable<UserProfile> {
    return this.api.put<UserProfile>('/user_profile', formData);
  }

  // Retrieve all profiles
  getAllProfiles(): Observable<Profile[]> {
    return this.api.get<Profile[]>('/get-profiles');
  }

  // Get only active profiles
  getAllActiveProfiles(): Observable<Profile[]> {
    return this.api.get<Profile[]>('/get-active-profiles');
  }

  // Edit a specific profile
  editProfile(formData: FormPayload): Observable<Profile[]> {
    return this.api.put<Profile[]>('/edit-profile', formData);
  }

  // Delete a profile. NOTE (cluster G): callers pass the whole profile object
  // (`this.profiles[this.profile_index]`), not an index — the old `index: number`
  // parameter only compiled because `profiles` was `any[]`.
  deleteProfile(profile: Profile): Observable<Profile[]> {
    return this.api.put<Profile[]>('/delete-profile', profile);
  }

  // Retrieve globals from backend; not local storage
  getGlobalsBackend(): Observable<Globals> {
    return this.api.get<Globals>('/get-globals');
  }

  // Edit global settings
  editGlobals(formData: FormPayload): Observable<Globals> {
    return this.api.put<Globals>('/edit-globals', formData);
  }

  // Test email functionality with provided form data
  testEmail(formData: FormPayload): Observable<unknown> {
    return this.api.post<unknown>('/test-email', formData);
  }

  // Request admin password reset
  adminPasswordResetRequest(formData: FormPayload): Observable<unknown> {
    return this.api.put<unknown>('/admin-reset-request', formData);
  }

  // Send a message using form data
  sendMessage(formData: FormPayload): Observable<Message> {
    return this.api.post<Message>('/send-message', formData);
  }

  // Retrieve all messages
  getMessages(): Observable<Message[]> {
    return this.api.get<Message[]>('/get-messages');
  }

  // Delete a message by index
  deleteMessage(index: number): Observable<Message[]> {
    return this.api.put<Message[]>('/delete-message', index);
  }

  // Edit profile picture using form data
  editProfilePicture(formData: FormData): Observable<UserProfile> {
    return this.api.put<UserProfile>('/edit-profile-picture', formData);
  }

  // Delete the current profile picture
  deleteProfilePicture(): Observable<UserProfile> {
    return this.api.delete<UserProfile>('/delete-profile-picture');
  }

  // Get utilization report data with form data. The backend answers a CSV
  // document — the data-reporting page wraps it in a Blob for download.
  getUtilizationReport(formData: FormPayload): Observable<string> {
    return this.api.put<string>('/get-utilization-data', formData);
  }

  // Retrieve backup status for a specific type (default is 'profiles')
  getBackupStatus(backup_type: string = 'profiles'): Observable<BackupStatus> {
    return this.api.get<BackupStatus>(`/get-${backup_type}-backup-status`);
  }

  // Create an internal backup for a specific type
  createInternalBackup(backup_type: string = 'profiles'): Observable<BackupState> {
    return this.api.get<BackupState>(`/create-${backup_type}-internal-backup`);
  }

  // Create an external backup for a specific type
  createExternalBackup(backup_type: string = 'profiles'): Observable<BackupState> {
    return this.api.get<BackupState>(`/create-${backup_type}-external-backup`);
  }

  // Upload an external backup with form data
  uploadExternalBackup(backup_type: string = 'profiles', formData: FormData): Observable<BackupState> {
    return this.api.put<BackupState>(`/upload-${backup_type}-external-backup`, formData);
  }

  // Download an external backup by opening it in a new tab
  downloadExternalBackup(download_url: string) {
    // Demo build (prompt 04 F): the old static subclass answered this with a
    // canned response and never opened a tab — there is no backend to
    // download from.
    if (environment.STATIC) { return; }
    if (this._doc.defaultView) { this._doc.defaultView.open(this.api.baseUrl + download_url, '_blank'); }
  }

  // Restore a backup. NOTE (cluster G): callers pass the internal/external
  // **boolean**, not a form dict — the old untyped parameter hid that.
  restoreBackup(backup_type: string = 'profiles', restore_internal: boolean): Observable<unknown> {
    return this.api.put<unknown>(`/restore-${backup_type}-backup`, restore_internal);
  }

  // Get event log data for a specific backup type
  getEventLogData(backup_type: string = 'profiles'): Observable<unknown> {
    return this.api.get<unknown>(`/get-${backup_type}-backup-event-log-data`);
  }

  // Clear event log data for a specific backup type
  clearEventLogData(backup_type: string = 'profiles'): Observable<unknown> {
    return this.api.get<unknown>(`/clear-${backup_type}-backup-event-log-data`);
  }

  // Resend verification token
  resendToken(): Observable<unknown> {
    return this.api.get<unknown>('/resend-token');
  }

  // Register a new admin with form data
  adminRegister(formData: FormPayload): Observable<unknown> {
    return this.api.put<unknown>('/admin-register', formData);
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