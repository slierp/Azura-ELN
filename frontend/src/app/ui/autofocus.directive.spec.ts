import { AutofocusDirective } from './autofocus.directive';

describe('AutofocusDirective', () => {
  it('should create an instance', () => {
    const el: any = { nativeElement: { focus: () => { /* noop */ } } };
    const doc: any = { defaultView: null };
    const directive = new AutofocusDirective(el, doc);
    expect(directive).toBeTruthy();
  });
});
