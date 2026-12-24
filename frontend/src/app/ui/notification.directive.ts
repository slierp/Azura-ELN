import { Directive, ElementRef, Renderer2, Input, OnInit, OnDestroy } from '@angular/core';

// B5: auto-dismiss delay (was a bare 5000 in the timer call). The shared
// NotificationService from prompt 03 B3 will replace this directive later.
const AUTO_DISMISS_MS = 5000;

@Directive({
  selector: '[appNotification]',
  standalone: true
})
export class NotificationDirective implements OnInit, OnDestroy {

  // Input property to accept notification message
  @Input('appNotification') message: string = '';

  // Input property to accept notification type (e.g., 'success', 'error', 'info')
  @Input() notificationType: 'success' | 'error' | 'info' = 'info';

  // B5: the created node and its removal timer are tracked so that
  // re-initialisation never stacks duplicates, the timer can never fire after
  // the host is destroyed, and removal is guarded against a detached parent.
  private notificationElement: HTMLElement | null = null;
  private removalTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(private el: ElementRef, private renderer: Renderer2) {}

  ngOnInit(): void {
    const container = this.el.nativeElement as HTMLElement;

    // B5: drop a stale child from a previous initialisation instead of stacking.
    this.cancelTimer();
    const stale = this.notificationElement;
    if (stale && stale.parentNode === container) {
      this.renderer.removeChild(container, stale);
    }
    this.notificationElement = null;

    // Create the notification element
    const notificationElement = this.renderer.createElement('div');

    // Set the text content of the notification
    const text = this.renderer.createText(this.message);
    this.renderer.appendChild(notificationElement, text);

    this.renderer.addClass(notificationElement, 'notification');
    this.renderer.addClass(notificationElement, 'p-2');

    // Apply styles based on notification type
    switch (this.notificationType) {
      case 'success':
        this.renderer.addClass(notificationElement, 'is-success');
        break;
      case 'error':
        this.renderer.addClass(notificationElement, 'is-danger');
        break;
      case 'info':
      default:
        this.renderer.addClass(notificationElement, 'is-info');
    }

    this.renderer.addClass(notificationElement, 'is-light');

    // Append the notification element to the container
    this.renderer.appendChild(container, notificationElement);
    this.notificationElement = notificationElement;

    // Automatically remove the notification after a delay; the timer is tracked
    // and the removal is guarded so a destroyed host cannot cause
    // removeChild-on-detached-parent errors.
    this.removalTimer = setTimeout(() => {
      this.removalTimer = null;
      const node = this.notificationElement;
      if (node && node === notificationElement) {
        this.notificationElement = null;
        if (node.parentNode === container) {
          this.renderer.removeChild(container, node);
        }
      }
    }, AUTO_DISMISS_MS);
  }

  ngOnDestroy(): void {
    this.cancelTimer();
    const node = this.notificationElement;
    this.notificationElement = null;
    if (node && node.parentNode) {
      this.renderer.removeChild(node.parentNode as HTMLElement, node);
    }
  }

  private cancelTimer(): void {
    if (this.removalTimer !== null) {
      clearTimeout(this.removalTimer);
      this.removalTimer = null;
    }
  }
}