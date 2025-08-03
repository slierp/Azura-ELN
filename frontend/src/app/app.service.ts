import { Injectable, Inject, isDevMode } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { DOCUMENT } from '@angular/common';
import { AppServiceCore } from './app.service.core';

@Injectable({
  providedIn: 'root'
})
export class AppService extends AppServiceCore {
  constructor(
    private _http: HttpClient,
    @Inject(DOCUMENT) private __doc: Document,
  ) { super(_http,__doc); }
}