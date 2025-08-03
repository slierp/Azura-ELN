import { Injectable, Inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { DOCUMENT } from '@angular/common';
import { AppService } from '../app.service';
import { SchedulingServiceCore } from './scheduling.service.core';

@Injectable({
  providedIn: 'root'
})
export class SchedulingService extends SchedulingServiceCore {

  constructor(
    private _appService: AppService,
    private _http: HttpClient,      
    @Inject(DOCUMENT) private __doc: Document,
  ) { super(_appService,_http,__doc); }

}
