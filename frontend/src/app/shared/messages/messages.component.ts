import { inject, Component, OnInit, Inject, DOCUMENT, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { convertAndFormatFromUTCDateTime } from '../../core/date-utils';
import { SharedService } from '../shared.service';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { Subscription } from 'rxjs';

import { RouterLink } from '@angular/router';
import { navfields, apiresponses, buttonfields } from '../../app.enums';
import { tooltips, extrafields, placeholders, notifications } from './messages.enums';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { NgClass } from '@angular/common';
import { LinkyModule } from 'ngx-linky';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { PageHeaderComponent } from '../../layout/page-header/page-header.component';
import { NotificationService } from '../../core/notification.service';
import { RefreshGuardService } from '../../core/refresh-guard.service';
import { describeApiError } from '../api-error';

interface Message {
  id: number;
  from_user: string;
  date: string
  message: string;
}

@Component({
    selector: 'app-messages',
    imports: [
        TooltipDirective, NgClass, ReactiveFormsModule, RouterLink, LinkyModule,
        FontAwesomeModule, PageHeaderComponent
    ],
    providers: [RefreshGuardService],
    templateUrl: './messages.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './messages.component.css'
})
export class MessagesComponent implements OnInit {

  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);
  // CRUD feedback + refresh cooldown come from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);
  public readonly refreshGuard = inject(RefreshGuardService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  public messages: Message[] = [];

  // `sending` drives the send-button spinner; the CRUD feedback flags
  // (send_success/send_fail/save_fail/read_success) and the refresh cooldown
  // moved to the cluster C services (prompt 04).
  sending: boolean = false;
  checked: boolean = false;

  messageForm: FormGroup | null = null;

  last_refresh: string = '';

  subscription!: Subscription;

  tooltips = tooltips;
  navfields = navfields;
  extrafields = extrafields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  placeholders = placeholders;
  notifications = notifications;

  page_section: string = 'other';
  page_component: string = 'messages';    
  page_privileges: number = 0;

  constructor(
    private sharedService: SharedService,    
    private formBuilder: FormBuilder,
    @Inject(DOCUMENT) private _doc: Document,
  ) {
  }

  ngOnInit(): void {
    this.session.refresh();
    this.initMessageForm();
    this.get_messages();
  }

  initMessageForm() {
    this.messageForm = this.formBuilder.group({
      to_user: ['', [Validators.required]],
      message: ['', [Validators.required]]
    }, { updateOn: 'blur' });
  }

  get to_user() { return this.messageForm?.get('to_user'); }
  get message() { return this.messageForm?.get('message'); }

  get_messages() {   
    this.refreshGuard.lock(3000);
    this.checked = true;

    this.subscription = this.sharedService.getMessages().subscribe({
      next: (res) => this.messages = res,
      error: (err) => {
        this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
      },
    });
  }

  deleteMessageSubmit(index: number) {
    this.sharedService.deleteMessage(index).subscribe({
      complete: () => {
        const find_index = this.messages.findIndex(msg => msg.id === index);
        if (find_index > -1) { 
          this.messages.splice(find_index, 1); 
        }
      },
      error: (err) => {
        this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
      },
    });
  }

  messageFormSubmit() {
    this.messageForm?.markAllAsTouched();
    if (!this.messageForm?.valid) { return; }
    
    this.sending = true;
    const formData = this.messageForm?.getRawValue();

    this.sharedService.sendMessage(formData).subscribe({
      complete: () => {
        this.notify.success(apiresponses.send_success);
        setTimeout(() => { 
          this.sending = false; 
          this.messageForm?.reset(); 
        }, 3000);
        setTimeout(() => { 
          this.get_messages(); 
        }, 5000);
      },
      error: (err) => {
        this.sending = false;
        this.notify.fail(`${apiresponses.send_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
      },
    });
  }

  convertDateTime(date: string) {
    return convertAndFormatFromUTCDateTime(date, this.locale, this.timezone);
  }
}
