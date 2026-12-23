import { Injectable, Inject, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

import { isDevMode, PLATFORM_ID } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';

/** Response shapes of the backend API (prompt 03, section E). */

/** PUT /register and PUT /reset-password may return a 2FA enrolment URL. */
export interface OtpEnrolmentResponse {
  otp_auth_url?: string;
}

/**
 * PUT /login returns either an empty/null body (login without 2FA — the session
 * cookie is set and the caller redirects) or the user id as a plain string
 * (2FA required — the caller then shows the OTP modal).
 */
export type LoginResponse = string | null;

/** Form payloads (shapes sent by the reactive forms; kept permissive). */
export interface RegisterPayload { email: string; password: string; name: string }
export interface LoginPayload { email: string; password: string; auto_login: boolean }
export interface LoginOtpPayload { otp: string; user_id: string; auto_login: boolean | null }
export interface ResetPasswordPayload { password1: string; password2: string }
export interface ResetRequestPayload { email: string; locale: string }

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

  register(formData: RegisterPayload): Observable<OtpEnrolmentResponse> {
    return this.http.put<OtpEnrolmentResponse>(`${this.backend_URL}/register`, formData);
  }

  login(formData: LoginPayload): Observable<LoginResponse> {

    // delete localstorage and expiration cookie (browser-only; no-op under SSR)
    if (this.isBrowser()) {
      if (this._doc.defaultView) { this._doc.defaultView.localStorage.clear() }
      this._doc.cookie = "expiration=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/; samesite=strict;";

      if ('auto_login' in formData && formData['auto_login']) {
        this._doc.defaultView?.localStorage.setItem('auto_login', 'true')
      }
    }

    return this.http.put<LoginResponse>(`${this.backend_URL}/login`, formData, this.requestOptions);
  }

  auto_login(): Observable<unknown> {
    return this.http.put(`${this.backend_URL}/auto-login`, {}, this.requestOptions);
  }

  login_otp(formData: LoginOtpPayload): Observable<unknown> {
    return this.http.put(`${this.backend_URL}/login-otp`, formData, this.requestOptions);
  }

  reset_password(formData: ResetPasswordPayload, id: string, token: string): Observable<OtpEnrolmentResponse> {
    return this.http.put<OtpEnrolmentResponse>(`${this.backend_URL}/reset-password/${id}/${token}`, formData, this.requestOptions);
  }

  reset_request(formData: ResetRequestPayload): Observable<unknown> {
    return this.http.put(`${this.backend_URL}/reset-request`, formData, this.requestOptions);
  }

  get_home_location(): string {
    return this._doc.location.origin;
  }

  get_auto_login_localstorage(): boolean {
    let setting: string | null = null;

    if (this.isBrowser() && this._doc.defaultView) {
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
