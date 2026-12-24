import { Component, Inject, DOCUMENT, ChangeDetectionStrategy } from '@angular/core';
import { RouterOutlet, RouterLink } from '@angular/router';

import { AppService } from './app.service';
import { NgClass } from '@angular/common';
import { TooltipDirective } from './ui/tooltip.directive';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { SharedService } from './shared/shared.service';
import { AppComponentCore } from './app.component.core';
import { NotificationFeedComponent } from './ui/notification-feed.component';

@Component({
    selector: 'app-root',
    imports: [RouterOutlet, RouterLink, NgClass, TooltipDirective, FontAwesomeModule, NotificationFeedComponent],
    templateUrl: './app.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './app.component.css'
})
export class AppComponent extends AppComponentCore {

  constructor(
    private _appService: AppService,
    @Inject(DOCUMENT) private __doc: Document,
    private _sharedService: SharedService,
  ) { super(_appService,__doc,_sharedService); }

}
