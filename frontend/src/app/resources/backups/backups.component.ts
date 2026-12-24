import { Component, ChangeDetectionStrategy } from '@angular/core';
import { tooltips, extrafields } from './backups.enums'
import { SharedBackupsComponent } from '../../shared/backups/backups.component'
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { RouterLink } from '@angular/router';
import { PageHeaderComponent } from '../../shared/page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';

@Component({
    selector: 'app-backups',
    imports: [FontAwesomeModule, TooltipDirective, RouterLink, PageHeaderComponent, NotificationDirective],
    templateUrl: '../../shared/backups/backups.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: '../../shared/backups/backups.component.css'
})
export class ResourcesBackupsComponent extends SharedBackupsComponent {

  override tooltips = tooltips;
  override extrafields = extrafields;

  override download_url: string = '/download-resources-external-backup';
  override backup_type: string = 'resources';
  
}
