import { Injectable, Inject, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';

import { AppService } from '../app.service';
import { Globals } from './models/globals.model';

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
  getUserProfile() {
    return this.http.get(`${this.django_url}/user_profile`, this.requestOptions);
  }

  // Edit existing user profile with new data
  editUserProfile(formData: any) {
    return this.http.put(`${this.django_url}/user_profile`, formData, this.requestOptions);
  }

  // Retrieve all profiles
  getAllProfiles() {
    return this.http.get(`${this.django_url}/get-profiles`, this.requestOptions);
  }

  // Get only active profiles
  getAllActiveProfiles() {
    return this.http.get(`${this.django_url}/get-active-profiles`, this.requestOptions);
  }

  // Edit a specific profile
  editProfile(formData: any) {
    return this.http.put(`${this.django_url}/edit-profile`, formData, this.requestOptions);
  }

  // Delete a profile by index
  deleteProfile(index: number) {
    return this.http.put(`${this.django_url}/delete-profile`, index, this.requestOptions);
  }

  // Retrieve globals from backend; not local storage
  getGlobalsBackend() {
    return this.http.get<Globals>(`${this.django_url}/get-globals`, this.requestOptions);
  }

  // Edit global settings
  editGlobals(formData: any) {
    return this.http.put(`${this.django_url}/edit-globals`, formData, this.requestOptions);
  }

  // Test email functionality with provided form data
  testEmail(formData: any) {
    return this.http.post(`${this.django_url}/test-email`, formData, this.requestOptions);
  }

  // Request admin password reset
  adminPasswordResetRequest(formData: any) {
    return this.http.put(`${this.django_url}/admin-reset-request`, formData, this.requestOptions);
  }

  // Send a message using form data
  sendMessage(formData: any) {
    return this.http.post(`${this.django_url}/send-message`, formData, this.requestOptions);
  }

  // Retrieve all messages
  getMessages() {
    return this.http.get(`${this.django_url}/get-messages`, this.requestOptions);
  }

  // Delete a message by index
  deleteMessage(index: number) {
    return this.http.put(`${this.django_url}/delete-message`, index, this.requestOptions);
  }

  // Edit profile picture using form data
  editProfilePicture(formData: any) {
    return this.http.put(`${this.django_url}/edit-profile-picture`, formData, this.requestOptions);
  }

  // Delete the current profile picture
  deleteProfilePicture() {
    return this.http.delete(`${this.django_url}/delete-profile-picture`, this.requestOptions);
  }

  // Get utilization report data with form data
  getUtilizationReport(formData: any) {
    return this.http.put(`${this.django_url}/get-utilization-data`, formData, this.requestOptions);
  }

  // Retrieve backup status for a specific type (default is 'profiles')
  getBackupStatus(backup_type: string = 'profiles') {
    return this.http.get(`${this.django_url}/get-${backup_type}-backup-status`, this.requestOptions);
  }

  // Create an internal backup for a specific type
  createInternalBackup(backup_type: string = 'profiles') {
    return this.http.get(`${this.django_url}/create-${backup_type}-internal-backup`, this.requestOptions);
  }

  // Create an external backup for a specific type
  createExternalBackup(backup_type: string = 'profiles') {
    return this.http.get(`${this.django_url}/create-${backup_type}-external-backup`, this.requestOptions);
  }

  // Upload an external backup with form data
  uploadExternalBackup(backup_type: string = 'profiles', formData: any) {
    return this.http.put(`${this.django_url}/upload-${backup_type}-external-backup`, formData, this.requestOptions);
  }

  // Download an external backup by opening it in a new tab
  downloadExternalBackup(download_url: string) {
    if (this._doc.defaultView) { this._doc.defaultView.open(this.django_url + download_url, '_blank'); }
  }

  // Restore a backup with form data
  restoreBackup(backup_type: string = 'profiles', formData: any) {
    return this.http.put(`${this.django_url}/restore-${backup_type}-backup`, formData, this.requestOptions);
  }

  // Get event log data for a specific backup type
  getEventLogData(backup_type: string = 'profiles') {
    return this.http.get(`${this.django_url}/get-${backup_type}-backup-event-log-data`, this.requestOptions);
  }

  // Clear event log data for a specific backup type
  clearEventLogData(backup_type: string = 'profiles') {
    return this.http.get(`${this.django_url}/clear-${backup_type}-backup-event-log-data`, this.requestOptions);
  }

  // Resend verification token
  resendToken() {
    return this.http.get(`${this.django_url}/resend-token`, this.requestOptions);
  }

  // Register a new admin with form data
  adminRegister(formData: any) {
    return this.http.put(`${this.django_url}/admin-register`, formData, this.requestOptions);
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