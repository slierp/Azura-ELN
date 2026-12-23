import { Injectable, Inject, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';

import { isDevMode, PLATFORM_ID } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';

@Injectable({
  providedIn: 'root'
})
export class AppService {

  backend_URL: string = 'http://localhost:8000/api';
  requestOptions = { withCredentials: true };

  constructor(
    private http: HttpClient,
    @Inject(DOCUMENT) private _doc: Document,
    @Inject(PLATFORM_ID) private platformId: object,
  ) {
    // Set the backend URL based on environment mode
    this.backend_URL = isDevMode() ? this.backend_URL : `${this._doc.location.origin}/backend/api`;
  }

  register(formData: any) {
    return this.http.put(`${this.backend_URL}/register`, formData);
  }

  login(formData: object) {

    // delete localstorage and expiration cookie (browser-only; no-op under SSR)
    if (this.isBrowser()) {
      if (this._doc.defaultView) { this._doc.defaultView.localStorage.clear() }
      this._doc.cookie = "expiration=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/; samesite=strict;";

      if('auto_login' in formData && formData['auto_login']) {
        this._doc.defaultView?.localStorage.setItem('auto_login','true')
      }
    }

    return this.http.put(`${this.backend_URL}/login`, formData, this.requestOptions);
  }

  auto_login() {
    return this.http.put(`${this.backend_URL}/auto-login`, {}, this.requestOptions);
  }  

  login_otp(formData: any) {
    return this.http.put(`${this.backend_URL}/login-otp`, formData, this.requestOptions);
  }

  reset_password(formData: any, id: string, token: string) {
    return this.http.put(`${this.backend_URL}/reset-password/${id}/${token}`, formData, this.requestOptions);    
  }

  reset_request(formData: any) {
    return this.http.put(`${this.backend_URL}/reset-request`, formData, this.requestOptions);    
  }  

  get_home_location(): string {
    return this._doc.location.origin;
  }

  get_auto_login_localstorage(): boolean {
    let setting: string | null = null;

    if(this.isBrowser() && this._doc.defaultView) {
      setting = this._doc.defaultView.localStorage.getItem('auto_login');
    }
    
    return setting === 'true';
  }

  redirect_to(url: string): void {
    this._doc.location.href = url;
  }

  /** True only in the browser (SSR/prerender safe). */
  private isBrowser(): boolean {
    return isPlatformBrowser(this.platformId);
  }
}
