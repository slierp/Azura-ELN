import { Injectable, Inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { DOCUMENT } from '@angular/common';
import { AppService } from '../app.service';
import { ResourcesServiceCore } from './resources.service.core';

@Injectable({
  providedIn: 'root'
})
export class ResourcesService extends ResourcesServiceCore {

  constructor(
    private _appService: AppService,
    private _http: HttpClient,      
    @Inject(DOCUMENT) private __doc: Document,
  ) { super(_appService,_http,__doc); }

}
