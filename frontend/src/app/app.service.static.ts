import { Injectable, Inject, isDevMode } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { DOCUMENT } from '@angular/common';
import { Observable } from 'rxjs';
import { AppServiceCore } from './app.service.core';

@Injectable({
  providedIn: 'root'
})
export class AppService extends AppServiceCore {

  constructor(
    private _http: HttpClient,
    @Inject(DOCUMENT) private __doc: Document,
  ) { super(_http,__doc); }  

  override logout(): Observable<Object> {
    const response = {"code": 200, "status":"success"};
    return new Observable((subscriber) => {setTimeout(()=>{subscriber.next(response);subscriber.complete();}, 300);});    
  }

  override getGlobals() {}
}