import { inject, Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { convertAndFormatFromUTCDateOnly } from '../../core/date-utils';
import { Subscription } from 'rxjs';
import { SharedService } from '../shared.service';
import { navfields, apiresponses } from '../../app.enums';
import { extrafields } from './list-profiles.enums';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { PageHeaderComponent } from '../page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { describeApiError } from '../api-error';

@Component({
    selector: 'app-list-profiles',
    imports: [FontAwesomeModule, PageHeaderComponent, NotificationDirective],
    templateUrl: './list-profiles.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './list-profiles.component.css'
})
export class ListProfilesComponent implements OnInit {
  // Array to store profiles
  public profiles: any[] = [];
  // URL for the profile picture link
  picture_link: string = "";

  // Locale and timezone settings
  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  // Flags for read success, error handling, and API response status
  read_success: boolean = true;
  error: string = '';
  api_response: boolean = false;

  // Subscription to handle ngOnInit lifecycle hook
  OnInitSubscription: Subscription;

  // Enums for navigation fields, extra fields, and API responses
  navfields = navfields;
  extrafields = extrafields;
  apiresponses = apiresponses;

  // Page-specific variables
  page_section: string = 'profiles';
  page_component: string = 'gallery';
  page_privileges: number = 0;

  constructor(
    private sharedService: SharedService,
  ) {
    // Initialize subscription object
    this.OnInitSubscription = new Subscription();
  }

  ngOnInit(): void {
    // Fetch all active profiles on component initialization
    this.getAllActiveProfiles();
  }

  getAllActiveProfiles() {
    // Get global settings (locale and timezone) from the session service
    this.session.refresh();

    // Subscribe to the API call for fetching profiles
    this.OnInitSubscription = this.sharedService.getAllActiveProfiles().subscribe(
      {
        next: (res: any) => {
          // Assign received profiles to the component's profiles array
          this.profiles = res;
          // Set flag indicating successful API response
          this.api_response = true;
        },
        error: (err) => {
          // Handle errors by setting the error message and flags
          this.error = describeApiError(err, apiresponses.noresponse);
          this.read_success = false;
          this.api_response = true;
          // Reset error handling flags after a delay
          setTimeout(() => { 
            this.read_success = true; 
            this.error = ''; 
          }, 10000);
        },
      }
    );
  }

  convertDateOnly(date: string) {
    // Convert and format date from UTC using shared service method
    return convertAndFormatFromUTCDateOnly(date, this.locale, this.timezone);
  }

  addServerPath(input: string) {
    // Append backend URL to the input path
    return this.sharedService.getBackendURL() + input;
  }
}