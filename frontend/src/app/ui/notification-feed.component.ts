import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { NotificationService } from '../core/notification.service';

/**
 * The single shell-level renderer for CRUD feedback notices (prompt 04, cluster C).
 * Replaces the per-page `<div class="notification …">` blocks and the
 * `[appNotification]` directive. Prompt 06 owns the final styling; this component
 * only positions the stack as a toast. Prompt 05 moved the notices onto the
 * theme's `.az-notice` family (info has no tinted variant in the theme yet,
 * so it renders as the neutral base notice).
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