import { Component, ChangeDetectionStrategy, inject } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { buttonfields } from '../../app.enums';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { extrafields } from './error.enums';

/**
 * Wildcard error page (prompt 06): the themed `PageShell` card instead of
 * the old bare hero band, showing the URL the wildcard caught plus a back
 * button to the main page.
 */
@Component({
    selector: 'app-error',
    imports: [RouterLink, FontAwesomeModule, PageShellComponent],
    templateUrl: './error.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './error.component.css'
})
export class ErrorComponent {
  readonly extrafields = extrafields;
  readonly backLabel = buttonfields.back;

  private readonly router = inject(Router);

  /** The URL the `**` route caught (shown as diagnostics). */
  readonly caughtUrl = this.router.url;
}