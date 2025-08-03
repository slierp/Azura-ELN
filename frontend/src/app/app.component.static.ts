import { Component, Inject } from '@angular/core';
import { RouterOutlet, RouterLink } from '@angular/router';
import { DOCUMENT } from '@angular/common';
import { AppService } from './app.service';
import { NgClass } from '@angular/common';
import { TooltipDirective } from './ui/tooltip.directive';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { SharedService } from './shared/shared.service';
import { AppComponentCore } from './app.component.core';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, NgClass, TooltipDirective, FontAwesomeModule],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css'
})
export class AppComponent extends AppComponentCore {

  constructor(
    private _appService: AppService,
    @Inject(DOCUMENT) private __doc: Document,
    public _library: FaIconLibrary,
    private _sharedService: SharedService,
  ) { super(_appService,__doc,_library,_sharedService); }

  override readExpirationDate() {}
}
