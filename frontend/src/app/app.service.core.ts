import { Injectable, Inject, isDevMode, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from './app.environment';
import { timezones } from './app.timezones';


@Injectable({
  providedIn: 'root'
})
export class AppServiceCore {
  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';
  fileserver_path: string = '';
  requestOptions = { withCredentials: true };
  backend_URL: string = 'http://localhost:8000/api';
  cookie_string: string;

  constructor(
    private http: HttpClient,
    @Inject(DOCUMENT) private _doc: Document,
  ) {
    // Set the backend URL based on environment mode
    this.backend_URL = isDevMode() ? this.backend_URL : `${this._doc.location.origin}/backend/api`;
    this.cookie_string = `${environment.COOKIE}=`;
  }

  logout() {
    // Logout endpoint to clear session and cookies
    return this.http.post(
      `${this.backend_URL}/logout`,
      {}, // the {} is really important here to be able to delete cookies for some godawful reason
      { withCredentials: true }
    );
  }

  logoutWrapper() {
    // Wrapper for logout function to handle post-logout actions
    this.logout().subscribe({
      complete: () => {
        this.clearCookieAndStorage();
        setTimeout(() => this.gotoPortal(), 300);
      },
      error: () => setTimeout(() => { this.clearCookieAndStorage(); this.gotoPortal(); }, 10 * 1000),
    });
  }

  clearCookieAndStorage() {
    // Clear localStorage except for 'auto_login'
    // (`defaultView` exists in the SSR window too, but without `localStorage` — B1.)
    if (this._doc.defaultView?.localStorage) {
      const autoLogin = this._doc.defaultView.localStorage.getItem('auto_login');
      this._doc.defaultView.localStorage.clear();
      if (autoLogin) { this._doc.defaultView.localStorage.setItem('auto_login', autoLogin); }
    }

    // Clear 'expiration' cookie if exists
    this.deleteCookieIfPresent('expiration');

    // Clear account privileges cookie if exists
    this.deleteCookieIfPresent(environment.COOKIE);
  }

  // B7: single robust cookie reader. Handles the quoted values Django's
  // SimpleCookie produces (e.g. `expiration="2026-12-24 10:00:00+00:00"`)
  // as well as bare ones, and returns null for absent cookies instead of
  // slicing with magic offsets — a malformed cookie used to silently produce
  // a mangled value (or an early logout).
  getCookie(name: string): string | null {
    if (!this._doc.cookie) { return null; }
    const prefix = `${name}=`;
    for (const part of this._doc.cookie.split(';')) {
      const cookie = part.trim();
      if (cookie.startsWith(prefix)) {
        let value = cookie.slice(prefix.length);
        // strip surrounding quotes if present (SimpleCookie quoting)
        if (value.length >= 2 && value.startsWith('"') && value.endsWith('"')) {
          value = value.slice(1, -1);
        }
        return value;
      }
    }
    return null;
  }

  deleteCookieIfPresent(cookieName: string) {
    if (this.getCookie(cookieName) !== null) {
      this._doc.cookie = `${cookieName}=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/;`;
    }
  }

  gotoPortal() {
    // Redirect to the portal page
    this._doc.location.href = encodeURI(`${this._doc.location.origin}/portal`);
  }

  getGlobals() {
    let locale: string | null = null;
    let timezone: string | null = null;
    let fileserver_path: string | null = null;

    // Try to read from localStorage
    // (`defaultView` exists in the SSR window too, but without `localStorage` — B1.)
    if (this._doc.defaultView?.localStorage) {
      try {
        locale = this._doc.defaultView.localStorage.getItem('locale');
        timezone = this._doc.defaultView.localStorage.getItem('timezone');
        fileserver_path = this._doc.defaultView.localStorage.getItem('fileserver_path');
      } catch (error) { }
    }

    // Fetch global settings from backend if localStorage fails
    if (!locale || !timezone || !fileserver_path) {
      this.http.get(`${this.backend_URL}/get-globals`, this.requestOptions).subscribe(
        {
          next: (res: any) => {
            if (res != null) {
              [this.locale, this.timezone] = this.calc(res);
              this.fileserver_path = res.fileserver_path;

              // Store fetched settings in localStorage
              if (this._doc.defaultView?.localStorage) {
                try {
                  this._doc.defaultView.localStorage.setItem('locale', this.locale);
                  this._doc.defaultView.localStorage.setItem('timezone', this.timezone);
                  this._doc.defaultView.localStorage.setItem('fileserver_path', this.fileserver_path);
                } catch (error) { }
              }
            }
          },
        }
      );
    }
  }

  getBackendURL() {
    return this.backend_URL;
  }

  getDevMode(): boolean {
    // Determine if the app is in production mode
    return !isDevMode();
  }

  calc(globals: any): [string, string] {
    const globeArea = environment.globe_areas[globals.globe_area];
    let areaTimezones: string[] = [];

    for (const timezone of timezones) {
      const split = timezone.split('/');
      if (split[0] === globeArea) { areaTimezones.push(split[1]); }
    }

    // Sort the area timezones
    areaTimezones.sort();

    // Construct the timezone and locale strings
    const timezone = `${globeArea}/${areaTimezones[globals.timezone]}`;
    const locale = environment.locales[globals.locale];

    return [locale, timezone];
  }

  goToLink(url: string) {
    if (this._doc.defaultView) { this._doc.defaultView.open(url, '_blank'); }
  }
}