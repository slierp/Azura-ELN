import { Directive, ElementRef, Renderer2, Input, OnInit } from '@angular/core';

@Directive({
  selector: '[appNotification]',
  standalone: true
})
export class NotificationDirective implements OnInit {

  // Input property to accept notification message
  @Input('appNotification') message: string = '';

  // Input property to accept notification type (e.g., 'success', 'error', 'info')
  @Input() notificationType: 'success' | 'error' | 'info' = 'info';

  constructor(private el: ElementRef, private renderer: Renderer2) {}

  ngOnInit(): void {
    // Create a notification container if it doesn't already exist
    const notificationContainer = this.el.nativeElement;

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
    this.renderer.appendChild(notificationContainer, notificationElement);

    // Automatically remove the notification after a delay (e.g., 5 seconds)
    setTimeout(() => {
      this.renderer.removeChild(notificationContainer, notificationElement);
    }, 5000);
  }
}
