import { Injectable, Inject, DOCUMENT } from '@angular/core';
import { HttpClient } from '@angular/common/http';

import { AppService } from '../app.service';
import { SharedServiceCore } from './shared.service.core';

@Injectable({
  providedIn: 'root'
})
export class SharedService extends SharedServiceCore{
  
    constructor(
      private _appService: AppService,
      private _http: HttpClient,      
      @Inject(DOCUMENT) private __doc: Document,
    ) { super(_appService,_http,__doc); }

}