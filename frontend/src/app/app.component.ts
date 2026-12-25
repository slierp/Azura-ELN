import { Component, Inject, DOCUMENT, ChangeDetectionStrategy } from '@angular/core';
import { RouterOutlet } from '@angular/router';

import { AppService } from './app.service';
import { SharedService } from './shared/shared.service';
import { AppComponentCore } from './app.component.core';
import { NoticeHostComponent } from './layout/notice-host/notice-host.component';
import { SideNavComponent } from './layout/side-nav/side-nav.component';
import { TopbarComponent } from './layout/topbar/topbar.component';
import { MobileNavDrawerComponent } from './layout/mobile-nav-drawer/mobile-nav-drawer.component';

/**
 * The app shell (prompt 06). Thin subclass of `AppComponentCore` — same
 * split as before the rewrite: the core class holds the session logic and
 * the decorator metadata, this file just re-declares the component for the
 * bootstrap tree and forwards the constructor.
 *
 * The 389-line template that rendered the navigation twice is replaced by
 * the `src/app/layout/` components (side nav, topbar, drawer, notice host)
 * orchestrated in `app.component.html`.
 */
@Component({
    selector: 'app-root',
    imports: [RouterOutlet, NoticeHostComponent, SideNavComponent, TopbarComponent, MobileNavDrawerComponent],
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