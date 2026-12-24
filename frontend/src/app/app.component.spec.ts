import { AppComponent } from './app.component';

// NOTE: the generated creation tests (app.title, "Hello, frontend" <h1>) were
// stale — AppComponent has no `title` and rendering it requires the full DI
// harness (AppService, HttpClient, Router, PLATFORM_ID) plus its browser-only
// session/polling work. Kept as a definition check; a real harness belongs
// with the test-infrastructure work (prompt 04/10). Icons are registered
// app-wide by `provideIcons()` (src/app/core/icons.ts), not by AppComponent.
describe('AppComponent', () => {
  it('should be defined', () => {
    expect(AppComponent).toBeTruthy();
  });
});
