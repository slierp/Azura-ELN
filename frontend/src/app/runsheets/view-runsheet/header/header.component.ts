import { Component, OnInit, Input, Output, EventEmitter, OnDestroy, Inject, DOCUMENT, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { RunsheetsService } from '../../runsheets.service';
import { Header } from '../../models/header.model'
import { states, priorities, headerfields, notifications, apiresponses, buttonfields } from '../../runsheets.enums'
import { tooltips, placeholders, extrafields } from './header.enums'
import { Subscription } from 'rxjs';

import { TooltipDirective } from '../../../ui/tooltip.directive';
import { NgClass } from '@angular/common';
import { LinkyModule } from 'ngx-linky';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { NotificationDirective } from '../../../ui/notification.directive';
import { describeApiError } from '../../../shared/api-error';

@Component({
    selector: 'app-header',
    imports: [TooltipDirective, ReactiveFormsModule, NgClass, LinkyModule, FontAwesomeModule, NotificationDirective],
    templateUrl: './header.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './header.component.css'
})
export class HeaderComponent implements OnInit, OnDestroy {
  @Input() header_view: Header = new Header();
  @Input() api_response: boolean = false;
  @Input() locale: string = 'en-GB';
  @Input() timezone: string = 'Europe/Amsterdam';
  @Input() fileserverPath: string = '';
  @Output() new_state = new EventEmitter<number>(); // inform other components about state change

  local_refresh: boolean = false; // local refresh to limit refresh instances
  header: Header = new Header();
  editHeaderForm: FormGroup | null = null;
  fileLinkForm: FormGroup | null = null;
  edit_mode: boolean = false;
  do_refresh: boolean = false;  

  states = states;
  priorities = priorities;
  tooltips = tooltips;
  notifications = notifications;
  placeholders = placeholders;
  apiresponses = apiresponses;
  extrafields = extrafields;
  buttonfields = buttonfields;
  headerfields = headerfields;

  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;

  error: string = '';
  subscription: Subscription = new Subscription();
  earliestDateSubscription: Subscription = new Subscription();
  completionDateSubscription: Subscription = new Subscription();

  filenames_list: string[] = []; // for storing all filenames that were saved in non-json format 
  filenames_list_unsaved: string[] = []; // for storing filenames that were not yet saved in non-json format 
  file_placeholder: string = 'http://192.168.0.1/fileserver/' + extrafields.filename;
  file_link_error: number = 0;

  constructor(
    private formBuilder: FormBuilder,
    private runsheetsService: RunsheetsService,
    @Inject(DOCUMENT) private _doc: Document,
    public library: FaIconLibrary,    
  ) {
    library.addIconPacks(fas); 
  }

  ngOnInit(): void {

    this.editHeaderForm = this.formBuilder.group({
      id: this.header.id,
      prefix: this.header.prefix,
      title: [this.header.title, [Validators.required]],
      budget_code: this.header.budget_code,
      description: this.header.description,
      created: this.header.created,
      earliest_date: this.header.earliest_date,
      completion_date: this.header.completion_date,
      priority: this.header.priority,
      state: this.header.state,
      involved: this.header.involved,
      filenames: this.header.filenames,
      file_link: this.fileserverPath, // only used for input reading; not saved to backend
    }, { updateOn: 'blur' }) 

    this.earliest_date?.valueChanges.subscribe(selectedValue => { this.limitDateTimeInput([selectedValue,true]); })
    this.completion_date?.valueChanges.subscribe(selectedValue => { this.limitDateTimeInput([selectedValue,false]); })    

    this.copy_header_view();
  }

  get title() { return this.editHeaderForm?.get('title'); }
  get earliest_date() { return this.editHeaderForm?.get('earliest_date'); }  
  get completion_date() { return this.editHeaderForm?.get('completion_date'); } 

  get file_link() {
    const control = this.editHeaderForm?.get('file_link');
    if(control) { return control.value }
  }

  ngOnDestroy(): void {    
    this.subscription?.unsubscribe();      
  }

  copy_header_view() {

    if (!this.api_response) {
      setTimeout(() => { this.copy_header_view(); }, 100);
      return;
    }

    this.header = { ...this.header_view };

    let default_file_link = '';

    if(this.fileserverPath.length) {
      const appendix = this.fileserverPath.includes('/') ? '/' : '\\';
      this.file_placeholder = `${this.fileserverPath}${this.header.prefix}${this.header.code}${appendix}${extrafields.filename}`;
      default_file_link = `${this.fileserverPath}${this.header.prefix}${this.header.code}${appendix}`;
    }    

    // enter django stored values into HeaderForm
    this.editHeaderForm?.patchValue({
      id: this.header.id,
      prefix: this.header.prefix,
      name: this.header.name,
      title: this.header.title,
      budget_code: this.header.budget_code,
      description: this.header.description,
      created: this.header.created,
      earliest_date: this.runsheetsService.convertFromUTCDateTime(this.header.earliest_date,this.timezone),
      completion_date: this.runsheetsService.convertFromUTCDateTime(this.header.completion_date,this.timezone),
      priority: this.header.priority,
      state: this.header.state,
      involved: this.header.involved,
      filenames: this.header.filenames,
      file_link: default_file_link,    
    });
    
    this.filenames_list = [];

    if (this.header.filenames?.length && JSON.parse(this.header.filenames).length) {
      this.filenames_list = this.filenames_list.concat(JSON.parse(this.header.filenames))
    }
    
    this.filenames_list_unsaved = [...this.filenames_list]; // copy needed and not a reference

    this.limitDateTimeInput();

    this.new_state.emit(this.header.state);
  }

  editHeaderFormSubmit() {

    if (!this.editHeaderForm?.valid) { return; }

    this.saving = true;

    var formData = this.editHeaderForm.getRawValue();

    formData['earliest_date'] = this.runsheetsService.convertToUTCDateTime(this.earliest_date?.value, this.timezone);
    formData['completion_date'] = this.runsheetsService.convertToUTCDateTime(this.completion_date?.value, this.timezone);

    formData['filenames'] = JSON.stringify(this.filenames_list_unsaved);    
    delete formData['file_link'];

    this.subscription = this.runsheetsService.editHeader(formData).subscribe(
      {
        next: (res: any) => {
          this.header = res;
          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; this.edit_mode = false;}, 3000);

          this.filenames_list = [...this.filenames_list_unsaved]; // copy needed and not a reference
          
          this.new_state.emit(this.header.state);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; }, 3000);
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );
  }

  printEmpty(input: string) {
    return input || '-';
  }

  limitDateTimeInput(input?: [string, boolean]) {

    // Limit date and time changes to full hours
    // Only work in strings and not Date objects to avoid timezone conversion issues
    // HTML input only accepts strings also
    
    let [_earliest_date, _completion_date] = [this.earliest_date?.value,this.completion_date?.value];    

    if(input && input[1]) { // new value for earliest date
      _earliest_date = input[0];
    }
    else if(input && !input[1]) { // new value for completion date
      _completion_date = input[0];
    }

    let [earliest_date, completion_date] = this.runsheetsService.limitTimeInputEarliestCompletion(_earliest_date, _completion_date);

    // return if values did not change
    if(this.formatDateTime(earliest_date) === this.formatDateTime(_earliest_date) && this.formatDateTime(completion_date) === this.formatDateTime(_completion_date)) return; 

    setTimeout(() => {
      this.editHeaderForm?.controls['earliest_date'].setValue(earliest_date);
      this.editHeaderForm?.controls['completion_date'].setValue(completion_date);
    }, 1000);  

  } 

  formatDateTime(date: string): string { // convert date format only
    return this.runsheetsService.formatDateTime(date,this.locale);
  }

  convertAndFormatFromUTCDateTime(date: string): string { // convert date from UTC and adjust format
    return this.runsheetsService.convertAndFormatFromUTCDateTime(date, this.locale, this.timezone);
  }

  goToLink(filename?: string){

    let url = 'about:blank';

    if(!filename) {
      const appendix = this.fileserverPath.includes('/') ? '/' : '\\';  
      url = `${this.fileserverPath}${this.header.prefix}${this.header.code}${appendix}`;
    }
    else { // go to particular file
      url = filename;
    }

    if(this._doc.defaultView) {this._doc.defaultView.open(url, "_blank");}
      
  }

  shortenFilename(filename: string): string {

    let result = filename;

    // remove path in filename
    const lastbackslash = result.lastIndexOf('\\')
    if(lastbackslash !== -1) { result = result.slice(lastbackslash+1) }

    const lastslash = result.lastIndexOf('/')
    if(lastslash !== -1) { result = result.slice(lastslash+1) }

    if(!result.length) { return extrafields.empty }

    // shorten filename and filename extension
    const lastdot = result.lastIndexOf('.')

    if(lastdot !== -1) {
      let truncate = false;
      if(lastdot > 16) truncate = true;

      let file_extension = result.slice(lastdot+1)

      if(file_extension.length > 4) file_extension = file_extension.slice(0,4);

      if(truncate) {
        result = `${result.slice(0, 16)}~.${file_extension}`;
      }      
    }
    else if(result.length > 16){
      result = `${result.slice(0, 16)}~`;
    }

    return result;
  }

  addFileCheck(): number {

    const _file_link = this.file_link;

    if(this.shortenFilename(_file_link) === extrafields.empty) { return 1;} // do not allow empty filenames
    if(this.filenames_list_unsaved.includes(_file_link)) { return 2; } // do not allow duplicates
    if(this.filenames_list_unsaved.length > 64) { return 3; } // do not allow an absurd amount of filenames    
    if(!(URL.canParse(_file_link) && new URL(_file_link))) { return 4; }; // do not allow invalid URLs

    return 0;
  }

  addFile(): void {
    const error = this.addFileCheck();
    if(error >= 1) { this.file_link_error = error; return; }
    this.file_link_error = 0;
    this.filenames_list_unsaved.push(this.file_link);
  }

  deleteFile(filename: string): void {
    this.filenames_list_unsaved = this.filenames_list_unsaved.filter(item => item !== filename);
  }

  copyFile(): void {
    if (navigator && navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(this.file_link);
    }
  }

  setFile(filename: string): void {
    this.editHeaderForm?.controls['file_link'].setValue(filename); 
  }

  pasteFile(): void {
    if (navigator && navigator.clipboard && navigator.clipboard.readText) {    
      navigator.clipboard.readText().then((clipText) => this.setFile(clipText));   
    }
  }  

}
