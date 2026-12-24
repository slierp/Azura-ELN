import { NotificationDirective } from './notification.directive';

// B5: the directive used to stack notification elements on re-initialisation
// and could call removeChild on a detached parent after the host was
// destroyed. These specs verify the tracked-node/tracked-timer behaviour.
describe('NotificationDirective', () => {
  function createDirective(message = 'hello', type: 'success' | 'error' | 'info' = 'info') {
    const container: any = { children: [] as any[] };
    const host: any = { nativeElement: container };

    const renderer: any = {
      createElement: () => ({ parentNode: null as any, classes: [] as string[], children: [] as any[] }),
      createText: (text: string) => ({ text }),
      appendChild: (parent: any, child: any) => {
        child.parentNode = parent;
        parent.children.push(child);
      },
      addClass: (el: any, cls: string) => { el.classes.push(cls); },
      removeChild: (parent: any, child: any) => {
        child.parentNode = null;
        const index = parent.children.indexOf(child);
        if (index >= 0) { parent.children.splice(index, 1); }
      },
    };

    const directive = new NotificationDirective(host, renderer);
    directive.message = message;
    directive.notificationType = type;
    return { directive, container };
  }

  it('should create an instance', () => {
    const { directive } = createDirective();
    expect(directive).toBeTruthy();
  });

  it('creates exactly one notification element even when re-initialised (B5: no stacking)', () => {
    const { directive, container } = createDirective();
    directive.ngOnInit();
    directive.ngOnInit();
    expect(container.children.length).toBe(1);
  });

  it('removes its element on destroy (B5: no removeChild on a detached parent)', () => {
    const { directive, container } = createDirective();
    directive.ngOnInit();
    expect(container.children.length).toBe(1);
    directive.ngOnDestroy();
    expect(container.children.length).toBe(0);
  });

  it('survives destroy before the auto-dismiss timer fires (B5: tracked timer)', () => {
    const { directive, container } = createDirective();
    directive.ngOnInit();
    directive.ngOnDestroy(); // cancels the pending removal timer
    expect(() => directive.ngOnDestroy()).not.toThrow();
    expect(container.children.length).toBe(0);
  });
});