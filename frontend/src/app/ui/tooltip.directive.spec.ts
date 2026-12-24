import { TooltipDirective } from './tooltip.directive';

// B4: the directive used to leave one hidden <span> per hover in the document
// body and scheduled untracked fade-out timers. These specs verify that nodes
// are detached, timers are cleared, and the accessibility hooks work —
// including the Definition-of-Done probe: after ~20 hovers the body holds
// zero tooltip nodes.
describe('TooltipDirective', () => {
  let body: any;
  let host: any;
  let doc: any;
  let renderer: any;

  beforeEach(() => {
    jasmine.clock().install();

    body = { children: [] as any[] };
    host = {
      nativeElement: {
        attrs: {} as Record<string, string>,
        getBoundingClientRect: () => ({ top: 0, bottom: 10, left: 0, right: 100, width: 100, height: 10 }),
      },
    };
    doc = {
      body,
      documentElement: { scrollTop: 0 },
      defaultView: {
        pageYOffset: 0,
        setTimeout: (fn: () => void, ms: number) => setTimeout(fn, ms),
        clearTimeout: (id: number) => clearTimeout(id),
      },
    };
    renderer = {
      createElement: () => ({
        id: '',
        parentNode: null as any,
        classes: [] as string[],
        children: [] as any[],
        getBoundingClientRect: () => ({ top: 0, bottom: 10, left: 0, right: 100, width: 100, height: 10 }),
      }),
      createText: (text: string) => ({ text }),
      appendChild: (parent: any, child: any) => {
        child.parentNode = parent;
        parent.children.push(child);
      },
      removeChild: (parent: any, child: any) => {
        child.parentNode = null;
        const index = parent.children.indexOf(child);
        if (index >= 0) { parent.children.splice(index, 1); }
      },
      addClass: (el: any, cls: string) => { el.classes.push(cls); },
      removeClass: (el: any, cls: string) => {
        el.classes = el.classes.filter((c: string) => c !== cls);
      },
      setAttribute: (el: any, name: string, value: string) => { el.attrs[name] = value; },
      removeAttribute: (el: any, name: string) => { delete el.attrs[name]; },
      setStyle: (el: any, prop: string, value: string) => { el.style = el.style || {}; el.style[prop] = value; },
    };
  });

  afterEach(() => {
    jasmine.clock().uninstall();
  });

  function createDirective(title = 'tip', placement = 'top') {
    const directive = new TooltipDirective(host, renderer, doc);
    directive.tooltipTitle = title;
    directive.placement = placement;
    return directive;
  }

  it('should create an instance', () => {
    expect(createDirective()).toBeTruthy();
  });

  it('keeps at most one node in the body across 20 hover cycles (B4: no accumulation)', () => {
    const directive = createDirective();
    for (let i = 0; i < 20; i++) {
      directive.onMouseEnter();
      expect(body.children.length).toBe(1);
      directive.onMouseLeave();
      jasmine.clock().tick(600); // fade-out delay is 500 ms
      expect(body.children.length).toBe(0);
    }
  });

  it('renders nothing for an empty title (B4)', () => {
    const directive = createDirective('');
    directive.show();
    expect(body.children.length).toBe(0);
  });

  it('sets aria-describedby on show and removes it on hide (B4 accessibility)', () => {
    const directive = createDirective();
    directive.show();
    expect(host.nativeElement.attrs['aria-describedby']).toBeTruthy();
    directive.hide();
    expect(host.nativeElement.attrs['aria-describedby']).toBeUndefined();
    jasmine.clock().tick(600);
    expect(body.children.length).toBe(0);
  });

  it('shows on focusin and hides on focusout (B4 accessibility)', () => {
    const directive = createDirective();
    directive.onFocusIn();
    expect(body.children.length).toBe(1);
    directive.onFocusOut();
    jasmine.clock().tick(600);
    expect(body.children.length).toBe(0);
  });

  it('removes the node and cancels the pending timer on destroy (B4)', () => {
    const directive = createDirective();
    directive.show();
    directive.ngOnDestroy();
    expect(body.children.length).toBe(0);
    expect(() => jasmine.clock().tick(600)).not.toThrow();
  });
});