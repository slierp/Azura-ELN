import { Component, Input, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder,ReactiveFormsModule, FormGroup } from '@angular/forms';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { RunsheetsService } from '../../../runsheets.service';
import { LinkyModule } from 'ngx-linky';
import { NotificationDirective } from '../../../../ui/notification.directive';
import { TooltipDirective } from '../../../../ui/tooltip.directive';
import { AutofocusDirective } from '../../../../ui/autofocus.directive';
import { extrafields, placeholders, tooltips } from '../steps.enums'
import { buttonfields, apiresponses } from '../../../runsheets.enums'
import { Step } from '../../../models/step.model'
import { describeApiError } from '../../../../shared/api-error';

@Component({
    selector: 'app-notes',
    imports: [
        LinkyModule,
        TooltipDirective,
        AutofocusDirective,
        ReactiveFormsModule,
        FontAwesomeModule,
        NotificationDirective,
    ],
    templateUrl: './notes.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: '../steps.component.css'
})
export class NotesComponent implements OnInit {
  @Input() headerId: number = 0;
  @Input() edit_mode: boolean = false; 
  @Input() show_add_note: boolean = false;  
  @Input() step: Step = new Step();

  editStepForm: FormGroup | null = null;

  notes: any[] = [];
  tooltips = tooltips;
  placeholders = placeholders;
  extrafields = extrafields;

  buttonfields = buttonfields;
  apiresponses = apiresponses;

  save_fail: boolean = false;
  error: string = '';

  constructor(
    private formBuilder: FormBuilder,
    private runsheetsService: RunsheetsService,
    public library: FaIconLibrary,      
  ) {
    library.addIconPacks(fas);
  }

  ngOnInit(): void {
    this.editStepForm = this.formBuilder.group({
      id: [this.step.id],
      notes: [''], // use form input for add note functionality
    })

    // initialize notes-related objects
    if (this.step.notes) { this.notes = JSON.parse(this.step.notes) }
  }


  addNote(): void {

    const noteText = this.editStepForm?.controls['notes'].value;

    if (!noteText) { return }

    if (this.notes.length >= 16) {
      this.error = extrafields.maxnotes;
      this.save_fail = true;
      setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
      return;
    }

    this.runsheetsService.addNote({ 'id': this.step.id, 'note_text': noteText }).subscribe(
      {
        next: (res) => {

          if (res) {
            this.notes = JSON.parse(res.toString())
          }

          this.editStepForm?.reset();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );
  }

  deleteNote(note_index: number): void {
    this.runsheetsService.deleteNote({ 'id': this.step.id, 'note_index': note_index }).subscribe(

      {
        next: (res) => {
          if (res) {
            this.notes = JSON.parse(res.toString())
          }
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }

    );
  }

}
