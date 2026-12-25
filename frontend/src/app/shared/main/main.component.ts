import { Component, OnInit, ChangeDetectionStrategy, inject } from '@angular/core';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { NavService } from '../../core/nav.service';
import { extrafields, notifications } from './main.enums';

/**
 * Dashboard (prompt 06): the `PageShell` frame + a quick-jump panel + tile
 * cards grouped by the prompt-04 nav sections (`NavService.sections`) — the
 * same model the sidebar and drawer render, with real `routerLink`s instead
 * of the old per-page shortcut copies.
 *
 * The logout tile is gone: logout lives in the topbar now (the shell owns it),
 * and the dashboard no longer talks to `AppService` directly.
 */
@Component({
    selector: 'app-main',
    imports: [ReactiveFormsModule, RouterLink, FontAwesomeModule, PageShellComponent],
    templateUrl: './main.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './main.component.css'
})
export class MainComponent implements OnInit {

  // Form groups for search and goto functionality
  searchForm: FormGroup | null = null;
  gotoForm: FormGroup | null = null;

  readonly extrafields = extrafields;
  readonly notifications = notifications;

  private readonly nav = inject(NavService);

  /** The five nav sections with their shortcut tiles, in menu order. */
  readonly sections = this.nav.sections;

  /** Messages entry ('other' bucket) — the one tile that is not a section. */
  readonly messagesItem = this.nav.lookup('other', 'messages');

  constructor(
    private formBuilder: FormBuilder,
    private router: Router,
  ) {
  }

  ngOnInit(): void {

    this.searchForm = this.formBuilder.group({
      search: ['', [Validators.required]],
    }, { updateOn: 'change' });

    this.gotoForm = this.formBuilder.group({
      code: ['', {
        validators: [Validators.required, Validators.pattern("^[0-9]*$")],
      }],
    }, { updateOn: 'change' });

   }

  // Getter methods for form controls
  get search() { return this.searchForm?.get('search'); }
  get code() { return this.gotoForm?.get('code'); }

  // Method to handle search form submission
  searchFormSubmit() {
    this.searchForm?.markAllAsTouched();

    if (!this.searchForm?.valid) {
      return;
    }

    this.router.navigate(['/experiments/sheets/' + this.search?.value + '/.']);
  }

  // Method to handle goto form submission
  gotoFormSubmit() {
    this.gotoForm?.markAllAsTouched();

    if (!this.gotoForm?.valid) {
      return;
    }

    this.router.navigate(['/experiments/sheet/' + this.code?.value + '/.']);
  }
}