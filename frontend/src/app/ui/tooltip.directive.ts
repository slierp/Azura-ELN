import { Directive, Input, ElementRef, HostListener, Renderer2, Inject, DOCUMENT, OnDestroy } from '@angular/core';

let nextTooltipId = 1;

@Directive({
  selector: '[tooltip]',
  standalone: true
})
export class TooltipDirective implements OnDestroy {

  @Input('tooltip') tooltipTitle: string | undefined = '';
  @Input() placement: string = '';
  delay: number = 500;
  tooltip: HTMLElement | null = null;

  offset: number = 10;

  // B4: the fade-out timer is tracked so a fast re-hover or a destroyed host can
  // never act on a detached node, and no callback fires after destroy.
  private hideTimer: number | null = null;

  constructor(private el: ElementRef, private renderer: Renderer2, @Inject(DOCUMENT) private _doc: Document) { }

  @HostListener('mouseenter')
  onMouseEnter() {
    if (!this.tooltip) { this.show(); }
  }

  @HostListener('mouseleave')
  onMouseLeave() {
    if (this.tooltip) { this.hide(); }
  }

  // B4 accessibility: keyboard users get the same tooltip as mouse users.
  @HostListener('focusin')
  onFocusIn() {
    if (!this.tooltip) { this.show(); }
  }

  @HostListener('focusout')
  onFocusOut() {
    if (this.tooltip) { this.hide(); }
  }

  show() {
    if (!this.tooltipTitle?.length) { return; }

    this.cancelHideTimer();
    this.create();
    const node = this.tooltip;
    if (!node) { return; }
    this.setPosition();
    this.renderer.addClass(node, 'ng-tooltip-show');
    this.renderer.addClass(node, 'noprint');
    // B4 accessibility: the host references its tooltip.
    this.renderer.setAttribute(this.el.nativeElement, 'aria-describedby', node.id);
  }

  hide() {
    this.cancelHideTimer();

    const node = this.tooltip;
    if (!node) { return; }

    this.renderer.removeClass(node, 'ng-tooltip-show');
    this.renderer.removeAttribute(this.el.nativeElement, 'aria-describedby');

    const view = this._doc.defaultView;
    if (!view) {
      this.detach(node);
      return;
    }
    this.hideTimer = view.setTimeout(() => {
      this.hideTimer = null;
      if (this.tooltip === node) { this.tooltip = null; }
      // B4: detach the node completely — it used to stay in the body (marked
      // `hidden`), so one span accumulated per hover.
      this.detach(node);
    }, this.delay);
  }

  create() {

    const span = this.renderer.createElement('span') as HTMLElement;
    span.id = `ng-tooltip-${nextTooltipId++}`;
    this.tooltip = span;

    this.renderer.appendChild(
      this.tooltip,
      this.renderer.createText(this.tooltipTitle ?? '')
    );

    this.renderer.appendChild(this._doc.body, this.tooltip);

    this.renderer.addClass(this.tooltip, 'ng-tooltip');
    this.renderer.addClass(this.tooltip, `ng-tooltip-${this.placement}`);

    this.renderer.setStyle(this.tooltip, '-webkit-transition', `opacity ${this.delay}ms`);
    this.renderer.setStyle(this.tooltip, '-moz-transition', `opacity ${this.delay}ms`);
    this.renderer.setStyle(this.tooltip, '-o-transition', `opacity ${this.delay}ms`);
    this.renderer.setStyle(this.tooltip, 'transition', `opacity ${this.delay}ms`);
  }

  setPosition() {

    const hostPos = this.el.nativeElement.getBoundingClientRect();

    let tooltipPos = { width: 0, height: 0 };
    if (this.tooltip) { tooltipPos = this.tooltip.getBoundingClientRect(); }

    let pageYOffset = 0;
    if (this._doc.defaultView) { pageYOffset = this._doc.defaultView.pageYOffset; }
    const scrollPos = pageYOffset || this._doc.documentElement.scrollTop || this._doc.body.scrollTop || 0;

    let top, left;

    if (this.placement === 'top') {
      top = hostPos.top - tooltipPos.height - this.offset;
      left = hostPos.left + (hostPos.width - tooltipPos.width) / 2;
    }

    if (this.placement === 'bottom') {
      top = hostPos.bottom + this.offset;
      left = hostPos.left + (hostPos.width - tooltipPos.width) / 2;
    }

    if (this.placement === 'left') {
      top = hostPos.top + (hostPos.height - tooltipPos.height) / 2;
      left = hostPos.left - tooltipPos.width - this.offset;
    }

    if (this.placement === 'right') {
      top = hostPos.top + (hostPos.height - tooltipPos.height) / 2;
      left = hostPos.right + this.offset;
    }

    this.renderer.setStyle(this.tooltip, 'top', `${top + scrollPos}px`);
    this.renderer.setStyle(this.tooltip, 'left', `${left}px`);
  }

  ngOnDestroy(): void {
    this.cancelHideTimer();
    if (this.tooltip) {
      this.detach(this.tooltip);
      this.tooltip = null;
    }
  }

  // B4: remove via the same Renderer2 that created the node, guarding against a
  // detached parent (the old removeChild "gave errors").
  private detach(node: HTMLElement): void {
    if (node.parentNode) {
      this.renderer.removeChild(node.parentNode, node);
    }
  }

  private cancelHideTimer(): void {
    if (this.hideTimer !== null && this._doc.defaultView) {
      this._doc.defaultView.clearTimeout(this.hideTimer);
    }
    this.hideTimer = null;
  }

}