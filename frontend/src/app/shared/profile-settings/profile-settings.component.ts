import { Component, OnInit, OnDestroy, Inject, DOCUMENT, ChangeDetectionStrategy, PLATFORM_ID, inject } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { convertAndFormatFromUTCDateTime, intToBoolArray } from '../../core/date-utils';
import { isPlatformBrowser } from '@angular/common';
import { FormBuilder, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { SharedService } from '../shared.service';
import { UserProfile } from '../models/user_profile.model';
import { Observable, Subscription } from 'rxjs';
import { navfields, apiresponses, buttonfields, privileges } from '../../app.enums';
import { tooltips, extrafields } from './profile-settings.enums';

import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RouterLink } from '@angular/router';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { SkeletonTableComponent } from '../../layout/skeleton-table/skeleton-table.component';
import { NotificationService } from '../../core/notification.service';
import { describeApiError } from '../api-error';

@Component({
    selector: 'app-profile-settings',
    imports: [TooltipDirective, FontAwesomeModule, ReactiveFormsModule, RouterLink, PageShellComponent, SkeletonTableComponent],
    templateUrl: './profile-settings.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './profile-settings.component.css'
})
export class ProfileSettingsComponent implements OnInit, OnDestroy {
  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  profile: UserProfile;

  // CRUD feedback comes from the cluster C spine (prompt 04); `saving` drives
  // the button spinners and `api_response` gates the render.
  protected readonly notify = inject(NotificationService);

  saving: boolean = false;
  api_response: boolean = false;

  firstNameForm: FormGroup | null = null;
  lastNameForm: FormGroup | null = null;

  OnInitSubscription: Subscription;

  private readonly platformId: Object = inject(PLATFORM_ID);

  fileName: string = '';

  tooltips = tooltips;
  navfields = navfields;
  privileges = privileges;
  extrafields = extrafields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;

  page_section: string = 'profiles';
  page_component: string = 'profile';  
  page_privileges: number = 0;

  constructor(
    private formBuilder: FormBuilder,
    private sharedService: SharedService,
    @Inject(DOCUMENT) private _doc: Document,
  ) { this.profile = new UserProfile(); this.OnInitSubscription = new Subscription(); }

  ngOnInit(): void {
    this.session.refresh();

    this.profile = new UserProfile(); //blank profile if django does not respond
    this.getUserProfile();
  }

  ngOnDestroy(): void {
    if (this.OnInitSubscription) {
      this.OnInitSubscription.unsubscribe();
    }
  }

  getUserProfile() {
    // B1: skip the backend fetch during prerender/SSR — it can never succeed
    // there and its failure spam polluted the build log. The forms are still
    // built so the prerendered markup matches client hydration.
    if (isPlatformBrowser(this.platformId)) {
      this.OnInitSubscription = this.sharedService.getUserProfile().subscribe(

        {
          next: (res) => {
            this.profile = res;
            this.api_response = true;
          },
          error: (err) => {
            this.api_response = true;
            this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          },
        }

      );
    }

    this.buildForms();
  }

  buildForms() {
    // build forms for editing all groups
    this.firstNameForm = this.formBuilder.group({
      first_name: this.profile.first_name,
    });

    this.lastNameForm = this.formBuilder.group({
      last_name: this.profile.last_name,
    });

  }

  private handleSave(obs: Observable<unknown>, completeCallback?: () => void) {
    this.saving = true;
    obs.subscribe(
      {
        complete: () => {
          this.notify.success(apiresponses.save_success);
          setTimeout(() => { this.saving = false; }, 3000);
          if (completeCallback) { setTimeout(completeCallback, 5000); }
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          setTimeout(() => { this.saving = false; }, 3000);
        },
      }
    );
  }

  updateFirstName() {
    this.handleSave(this.sharedService.editUserProfile(this.firstNameForm?.getRawValue()));
  }

  updateLastName() {
    this.handleSave(this.sharedService.editUserProfile(this.lastNameForm?.getRawValue()));
  }

  onFileSelected(event: Event) {
    const inputElement = event.target as HTMLInputElement;
    if(!inputElement || !inputElement.files) return;
    const file: File = inputElement.files[0];

    if (file) {
      this.fileName = file.name;
      const formData = new FormData();
      formData.append("profile_picture", file);
      this.handleSave(this.sharedService.editProfilePicture(formData));
    }
  }

  deleteProfilePicture() {
    this.handleSave(this.sharedService.deleteProfilePicture());
  }

  convertDateTime(date: string) {
    return convertAndFormatFromUTCDateTime(date,this.locale,this.timezone)
  }

  countBooleanLength(index: number, array: boolean[]): number {

    if (index >= array.length) { return 0; }

    let count = 0;
    for (let i = index; i < array.length; i++) {
      if (array[i]) {
        count++;
      }
      else { break; }
    }

    return count;

  }

  printRunsheetAccess() {

    let prefixes = Array.from({ length: 26 }, (_, i) => String.fromCharCode(i + 65));

    let boolArray = intToBoolArray(this.profile.runsheet_access).reverse();

    let prefix_list = '';
    let index = 0;

    while (true) {

      if (boolArray[index]) {

        let runsheet_range: number = this.countBooleanLength(index, boolArray)

        if (runsheet_range == 0) { break; }

        if (prefix_list.length) { prefix_list = prefix_list.concat(','); }

        if (runsheet_range > 2) {
          prefix_list = prefix_list.concat(prefixes[index] + '-' + prefixes[index + runsheet_range - 1]);
        }
        else if (runsheet_range > 1) { prefix_list = prefix_list.concat(prefixes[index] + ',' + prefixes[index + 1]); }
        else { prefix_list = prefix_list.concat(prefixes[index]); }

        index += runsheet_range;
      }

      index += 1;

      if (index >= 26) { break; }
    }

    if (!prefix_list.length) { prefix_list = '-'; }

    return prefix_list;
  }

  resendTokenSubmit() {
    this.handleSave(this.sharedService.resendToken(), () => this._doc.location.reload());
  }
}
