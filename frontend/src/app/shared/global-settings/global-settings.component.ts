import { Component, OnInit, OnDestroy, Inject, DOCUMENT, ChangeDetectionStrategy, inject } from '@angular/core';

import { FormBuilder, Validators, ValidatorFn, AbstractControl, ValidationErrors, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { environment } from '../../app.environment';
import { timezones } from '../../app.timezones';
import { SharedService } from '../shared.service';
import { SessionService } from '../../core/session.service';
import { Globals } from '../models/globals.model';
import { Subscription } from 'rxjs';
import { navfields, apiresponses, buttonfields, privileges } from '../../app.enums';
import { tooltips, extrafields } from './global-settings.enums';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { NgClass } from '@angular/common';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RouterLink } from '@angular/router';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { SkeletonTableComponent } from '../../layout/skeleton-table/skeleton-table.component';
import { NotificationService } from '../../core/notification.service';
import { describeApiError } from '../api-error';

export function urlValidator(): ValidatorFn {
  return (control: AbstractControl): ValidationErrors | null => {
    const value = control.value;
    if (!value) { return null; }
    try {
      new URL(value);
      return null;
    } catch (_) {
      return { invalidUrl: true };
    }
  }
}

@Component({
    selector: 'app-global-settings',
    imports: [
        ReactiveFormsModule, TooltipDirective, NgClass, FontAwesomeModule, RouterLink, PageShellComponent, SkeletonTableComponent
    ],
    templateUrl: './global-settings.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './global-settings.component.css'
})
export class GlobalSettingsComponent implements OnInit, OnDestroy {
  // CRUD feedback comes from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);

  locales = environment.locales;
  globe_areas = environment.globe_areas;
  timezones = timezones.sort();
  // Session-derived snapshot; calc() refines both from the form below.
  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';
  formats: string[] = ['24h D/M/Y', '12h M/D/Y'];

  globals: Globals | null = null; // for receiving django objects
  form: FormGroup | null = null;
  area_timezones: string[] = [];

  globe_area: string = '';
  time: string = '';
  date: string = '';

  // `api_response` gates the form render; the CRUD feedback flags
  // (read_success/save_success/save_fail) moved to the cluster C service (prompt 04).
  saving: boolean = false;

  api_response: boolean = false;

  OnInitSubscription: Subscription;

  disabled: boolean = false;
  changed_locale: string = '';

  tooltips = tooltips;
  navfields = navfields;
  privileges = privileges;
  extrafields = extrafields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;

  page_section: string = 'global';
  page_component: string = 'globalsettings';
  page_privileges: number = 2;

  constructor(private formBuilder: FormBuilder,
              private sharedService: SharedService,
              @Inject(DOCUMENT) private _doc: Document,
            ) {
    this.OnInitSubscription = new Subscription();
  }

  // Session-derived privilege gating comes from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);

  ngOnInit(): void {
    this.session.refresh();
    // Initial snapshot of the session locale/timezone; calc() refines both
    // from the backend globals once they arrive.
    this.locale = this.session.locale();
    this.timezone = this.session.timezone();

    if (!this.session.isAdmin()) {
      this.disabled = true;
    }

    this.buildForms();
    this.calc();
    this.loadBackendGlobals();
  }

  ngOnDestroy(): void {
    this.OnInitSubscription?.unsubscribe();    
  }

  loadBackendGlobals() {
    this.OnInitSubscription = this.sharedService.getGlobalsBackend().subscribe({
      next: (res: Globals) => {
        this.api_response = true;
        if (res) { this.globals = res; }

        this.buildForms();
        this.calc();
      },
      error: () => {
        this.api_response = true;
      }
    });
  }

  buildForms() {
    // Build forms for editing all groups
    this.form = this.formBuilder.group({
      locale: [this.globals?.locale, Validators.required],
      globe_area: [this.globals?.globe_area, Validators.required],
      timezone: [this.globals?.timezone, Validators.required],
      fileserver_path: [this.globals?.fileserver_path, { validators: [urlValidator()], updateOn: 'blur' }],
      enforce_2fa: this.globals?.enforce_2fa,
      ical_password: ['', { validators: [Validators.pattern("^[a-zA-Z0-9]*$")], updateOn: 'blur' }],
    });
  }

  get ical_password() { return this.form?.get('ical_password'); }
  get fileserver_path() { return this.form?.get('fileserver_path'); }

  toggle_enforce_2fa() {
    const control = this.form?.get('enforce_2fa');
    if (control) {
      control.setValue(!control.value);
      control.markAsTouched();
    }
  }

  submit() {
    this.form?.markAllAsTouched();

    if (!this.form?.valid) { return; }

    this.saving = true;

    this.sharedService.editGlobals(this.form.getRawValue()).subscribe({
      complete: () => {

        if (this._doc.defaultView) {
          this._doc.defaultView.localStorage.setItem('locale', this.locale);
          this._doc.defaultView.localStorage.setItem('timezone', this.timezone);
          this._doc.defaultView.localStorage.setItem('fileserver_path', this.fileserver_path?.value);
        }

        this.notify.success(apiresponses.save_success);
        setTimeout(() => { this.saving = false; }, 3000);
      },
      error: (err) => {
        this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        setTimeout(() => { this.saving = false; }, 3000);
      }
    });
  }

  changeGlobeArea() {
    this.form?.controls['timezone'].setValue(0);
    this.calc();
  }

  calc() {
    if (!this.api_response) { return; }

    const globeAreaIndex = this.form?.controls['globe_area'].value;
    this.globe_area = this.globe_areas[globeAreaIndex];
    this.area_timezones = [];

    for (const timezone of this.timezones) {
      const split = timezone.split('/');
      if (split[0] === this.globe_area) { this.area_timezones.push(split[1]); }
    };

    this.area_timezones = this.area_timezones.sort();

    if (this.form?.controls['timezone'].value > this.area_timezones.length) { this.form?.controls['timezone'].setValue(0); }

    const areaIndex = this.form?.controls['globe_area'].value;
    const zoneIndex = this.form?.controls['timezone'].value;
    this.locale = this.locales[this.form?.controls['locale'].value];

    this.timezone = `${this.globe_areas[areaIndex]}/${this.area_timezones[zoneIndex]}`;

    // Time used here is sent by serve; not browser time
    const globalsTime = new Date(this.globals?.time + 'Z');
    this.date = globalsTime.toLocaleString(this.locale, { timeZone: this.timezone, day: '2-digit', month: '2-digit', year: '2-digit' });
    this.time = globalsTime.toLocaleString(this.locale, { timeZone: this.timezone, hour: '2-digit', minute: '2-digit' });

    this.changed_locale = 'selected-transition';
    setTimeout(() => { this.changed_locale = ''; }, 1000);

    /*
    // for testing all timezones
    for (let i = 0; i < this.timezones.length; i++) {
      let timezone = this.timezones[i];
      let date = new Date(this.globals?.time + 'Z').toLocaleString(this.locale, { timeZone: timezone, day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' })
      console.log(timezone + ' ' + date)
    }
    */    
  }

  suggestTimezone() {
    return Intl.DateTimeFormat().resolvedOptions().timeZone;
  }

  goToPath() {
    if (this.fileserver_path) {
      this.sharedService.goToLink(this.fileserver_path.value + "A1/");
    }
  }
}
