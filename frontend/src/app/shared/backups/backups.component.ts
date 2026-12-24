import { Component, OnInit, Inject, DOCUMENT, ChangeDetectionStrategy } from '@angular/core';
import { navfields, apiresponses, buttonfields, privileges } from '../../app.enums';
import { tooltips, extrafields } from './backups.enums';
import { SharedService } from '../shared.service';
import { environment } from '../../app.environment';

import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { RouterLink } from '@angular/router';
import { PageHeaderComponent } from '../page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { describeApiError } from '../api-error';

@Component({
    selector: 'app-shared-backups',
    imports: [TooltipDirective, FontAwesomeModule, RouterLink, PageHeaderComponent, NotificationDirective],
    templateUrl: './backups.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrls: ['./backups.component.css']
})
export class SharedBackupsComponent implements OnInit {
  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';
  type: string = '';

  navfields = navfields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  privileges = privileges;
  tooltips = tooltips;
  extrafields = extrafields;

  read_success: boolean = true;
  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  error: string = '';
  disabled: boolean = false;
  restore_success: boolean = false;
  restore_fail: boolean = false;
  processing_events: boolean = false;

  int_last_update: string = '-';
  ext_last_update: string = '-';

  confirm_restore: boolean = false;
  confirm_int_restore: boolean = false;
  confirm_ext_restore: boolean = false;

  download_url: string = '/download-profiles-external-backup';
  backup_type: string = 'profiles';
  enable_events: boolean = false;

  page_section: string = 'other';
  page_component: string = 'backups';
  page_privileges: number = 2;

  public events: any = [];

  constructor(
    public service: SharedService,
    @Inject(DOCUMENT) public _doc: Document,
    public library: FaIconLibrary,
  ) {
    this.library.addIconPacks(fas);
  }

  ngOnInit(): void {
    // Initialize component by fetching globals and backup status
    this.getGlobals();
    this.getBackupStatus();
  }

  getGlobals(): void {
    // Fetch global settings from the service and set them to component properties
    [this.locale, this.timezone, this.type] = this.service.getGlobals();

    // Disable certain functionalities if not an admin
    if (this.type !== environment.COOKIE_VALUE_ADMIN) {
      this.disabled = true;
    }
  }

  createInternalBackup(): void {
    // Create internal backup and handle success or failure
    if (this.disabled) { return; }

    this.saving = true;

    this.service.createInternalBackup(this.backup_type).subscribe(
      {
        next: (res: any) => {
          this.int_last_update = this.convertDateTime(res.last_update);
          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; }, 5000);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
        }
      }
    );
  }

  createExternalBackup(): void {
    // Create external backup and handle success or failure
    if (this.disabled) { return; }

    this.saving = true;

    this.service.createExternalBackup(this.backup_type).subscribe(
      {
        next: (res: any) => {
          this.ext_last_update = this.convertDateTime(res.last_update);
          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; }, 5000);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
        }
      }
    );
  }

  restoreBackup(internal: boolean): void {
    // Restore backup from internal or external and handle success or failure
    if (this.disabled) { return; }

    this.saving = true;

    this.service.restoreBackup(this.backup_type, internal).subscribe(
      {
        next: () => {
          this.restore_success = true;
          setTimeout(() => { this.saving = false; this.restore_success = false; }, 5000);
          this.cancelConfirm();
        },
        error: (err) => {
          this.cancelConfirm();
          this.error = describeApiError(err, apiresponses.noresponse);
          this.restore_fail = true;
          setTimeout(() => { this.saving = false; this.restore_fail = false; this.error = ''; }, 20000);
        }
      }
    );
  }

  getBackupStatus(): void {
    // Fetch the status of internal and external backups
    if (this.disabled) { return; }

    this.service.getBackupStatus(this.backup_type).subscribe(
      {
        next: (res: any) => {
          this.int_last_update = this.convertDateTime(res.internal.last_update);
          this.ext_last_update = this.convertDateTime(res.external.last_update);
        }
      }
    );
  }

  downloadExternalBackup(): void {
    // Download external backup
    if (this.disabled) { return; }

    this.service.downloadExternalBackup(this.download_url);
  }

  onFileSelected(event: Event): void {
    const file = event.target as HTMLInputElement;

    if (file && file.files && file.files.length > 0) {

      const formData = new FormData();
      formData.append("backup", file.files[0]);

      this.saving = true;

      this.service.uploadExternalBackup(this.backup_type, formData).subscribe(
        {
          next: (res: any) => {
            this.ext_last_update = this.convertDateTime(res.last_update);
            this.save_success = true;
            setTimeout(() => { this.saving = false; this.save_success = false; }, 5000);
          },
          error: (err) => {
            this.save_fail = true;
            this.error = describeApiError(err, apiresponses.noresponse);
            setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
          }
        }
      );
    }
  } 

  confirmRestore(input: boolean): void {
    // Confirm restore operation
    this.confirm_restore = true;
    input ? this.confirm_int_restore = true : this.confirm_ext_restore = true;
  }

  cancelConfirm(): void {
    // Cancel any ongoing confirmation
    this.confirm_restore = false;
    this.confirm_int_restore = false;
    this.confirm_ext_restore = false;
  }

  disable_ext_create(): boolean {
    // Disable external backup creation if internal last update is not available
    return this.int_last_update.length <= 1;
  }

  disable_download(): boolean {
    // Disable download functionality if external last update is not available
    return this.ext_last_update.length <= 1;
  }

  disable_int_restore(): boolean {
    // Disable internal backup restore if internal last update is not available
    return this.int_last_update.length <= 1;
  }

  disable_ext_restore(): boolean {
    // Disable external backup restore if external last update is not available
    return this.ext_last_update.length <= 1;
  }

  convertDateTime(date: string | undefined): string {
    // Convert and format the given date from UTC to local timezone
    if (!date) { return '-'; }
    return this.service.convertAndFormatFromUTCDateTime(date, this.locale, this.timezone);
  }

  getEvents(): void {
    // Fetch event log data
    this.processing_events = true;

    this.service.getEventLogData(this.backup_type).subscribe(
      {
        next: (res) => {
          this.enable_events = true;
          this.events = res || [];
          setTimeout(() => { this.processing_events = false; }, 3000);
        },
        error: () => {
          setTimeout(() => { this.processing_events = false; }, 3000);
        }
      }
    );
  }

  clearEvents(): void {
    // Clear event log data
    this.processing_events = true;

    this.service.clearEventLogData(this.backup_type).subscribe(
      {
        complete: () => {
          this.events = [];
          setTimeout(() => { this.processing_events = false; }, 3000);
        },
        error: () => {
          setTimeout(() => { this.processing_events = false; }, 3000);
        }
      }
    );
  }

  convertAndFormatFromUTCDateTime(date: string): string {
    // Convert and format the given date from UTC to local timezone
    return this.service.convertAndFormatFromUTCDateTime(date, this.locale, this.timezone);
  }
}