import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { NotificationService } from '../core/notification.service';

/**
 * The single shell-level renderer for CRUD feedback notices (prompt 04, cluster C).
 * Replaces the per-page `<div class="notification …">` blocks and the
 * `[appNotification]` directive. Prompt 06 owns the final styling; this component
 * only positions the stack as a toast and applies Bulma's notification colour
 * classes so the look matches what users saw before the migration.
 */
@Component({
  selector: 'app-notification-feed',
  templateUrl: './notification-feed.component.html',
  styleUrl: './notification-feed.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class NotificationFeedComponent {
  // Reactive state from the service; the template re-renders when it changes.
  readonly notifications = inject(NotificationService).notifications;
}