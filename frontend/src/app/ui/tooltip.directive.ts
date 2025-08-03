import { Directive, Input, ElementRef, HostListener, Renderer2, Inject } from '@angular/core';
import { DOCUMENT } from '@angular/common';

@Directive({
  selector: '[tooltip]',
  standalone: true
})
export class TooltipDirective {

  @Input('tooltip') tooltipTitle: string = '';
  @Input() placement: string = '';
  delay: number = 500;
  tooltip: HTMLElement | null = null;

  offset: number = 10;

  timeout_interrupt: boolean = false;

  constructor(private el: ElementRef, private renderer: Renderer2, @Inject(DOCUMENT) private _doc: Document) { }

  @HostListener('mouseenter') onMouseEnter() {
    if (!this.tooltip) { this.show(); }
  }

  @HostListener('mouseleave') onMouseLeave() {
    if (this.tooltip) { this.hide(); }
  }

  show() {

    if (!this.tooltipTitle.length) { return; }

    this.create();
    this.setPosition();
    this.renderer.addClass(this.tooltip, 'ng-tooltip-show');
    this.renderer.addClass(this.tooltip, 'noprint');    
  }

  hide() {
    this.timeout_interrupt = true;

    this.renderer.removeClass(this.tooltip, 'ng-tooltip-show');

    if (this._doc.defaultView) {
      this._doc.defaultView.setTimeout(() => {

        if (this.tooltip) {
          this.tooltip.hidden = true;
          //this.renderer.removeChild(document.body, this.tooltip); // gave errors but ideally would be removed
          this.tooltip = null;
        }

      }, 500);
    }
  }

  create() {

    this.tooltip = this.renderer.createElement('span');

    this.renderer.appendChild(
      this.tooltip,
      this.renderer.createText(this.tooltipTitle)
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

    var tooltipPos = {'width': 0,'height': 0};
    if (this.tooltip) { tooltipPos = this.tooltip.getBoundingClientRect(); }

    let pageYOffset = 0
    if (this._doc.defaultView) { pageYOffset = this._doc.defaultView.pageYOffset }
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

  ngOnDestroy() {
    if (this.tooltip) { this.tooltip.remove(); }
  }

}
