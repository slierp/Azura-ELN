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
import { PageHeaderComponent } from '../page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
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
        FontAwesomeModule, PageHeaderComponent, NotificationDirective
    ],
    templateUrl: './messages.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './messages.component.css'
})
export class MessagesComponent implements OnInit {

  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  public messages: Message[] = [];

  send_success: boolean = false;
  send_fail: boolean = false;
  save_fail: boolean = false;  
  saving: boolean = false;
  read_success: boolean = true;
  sending: boolean = false;
  dorefresh: boolean = false;
  enable_refresh: boolean = false;
  error: string = '';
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
    this.enable_refresh = false;
    this.checked = true;

    this.subscription = this.sharedService.getMessages().subscribe({
      next: (res: any) => this.messages = res,
      error: (err) => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.read_success = false;
        setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
      },
    });

    setTimeout(() => { this.enable_refresh = true; }, 3000);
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
        this.error = describeApiError(err, apiresponses.noresponse);
        this.save_fail = true;
        setTimeout(() => { this.save_fail = false; this.error = ''; }, 10000);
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
        this.send_success = true;
        setTimeout(() => { 
          this.sending = false; 
          this.messageForm?.reset(); 
        }, 3000);
        setTimeout(() => { 
          this.send_success = false; 
          this.get_messages(); 
        }, 5000);
      },
      error: (err) => {
        this.sending = false;
        this.error = describeApiError(err, apiresponses.noresponse);
        this.send_fail = true;
        setTimeout(() => { this.send_fail = false; this.error = ''; }, 5000);
      },
    });
  }

  convertDateTime(date: string) {
    return convertAndFormatFromUTCDateTime(date, this.locale, this.timezone);
  }
}
