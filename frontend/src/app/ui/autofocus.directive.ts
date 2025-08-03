import { Directive, ElementRef, Inject } from '@angular/core';
import { DOCUMENT } from '@angular/common';

@Directive({
  selector: '[autofocus-ext]',
  standalone: true
})
export class AutofocusDirective {

  constructor(
    private el: ElementRef,
    @Inject(DOCUMENT) private _doc: Document
  ) { }

  ngAfterViewInit() {
    if (this._doc.defaultView) {
      this._doc.defaultView.setTimeout(() => {
        this.el.nativeElement.focus();
      }, 100);
    }
  }

}
