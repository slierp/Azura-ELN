import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { NotificationService } from '../../core/notification.service';
import { buttonfields } from '../../app.enums';

/**
 * The single shell-level renderer for CRUD feedback notices (prompt 04 C,
 * styled in prompt 06 F). Replaces the per-page `<div class="notification …">`
 * blocks and the `[appNotification]` directive.
 *
 * Fixed stack: top-right on desktop, full-width along the top on mobile.
 * `aria-live="polite"` announces new notices; every notice carries a dismiss
 * button; auto-dismiss timings come from the prompt-03 service constants.
 */
@Component({
  selector: 'app-notice-host',
  imports: [FontAwesomeModule],
  templateUrl: './notice-host.component.html',
  styleUrl: './notice-host.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class NoticeHostComponent {
  private readonly notifications = inject(NotificationService);
  readonly notices = this.notifications.notifications;
  readonly dismissCloseLabel = buttonfields.close;

  dismiss(id: number): void {
    this.notifications.dismiss(id);
  }
}