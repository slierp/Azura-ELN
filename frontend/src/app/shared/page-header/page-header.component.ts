import { Component, Input, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { environment } from '../../app.environment';

// Importing shortcut definitions and privileges
import {
  schedule_shortcuts,
  runsheet_shortcuts,
  facilities_shortcuts,
  profiles_shortcuts,
  global_shortcuts,
  other_shortcuts
} from '../../app.shortcuts';
import { privileges } from '../../app.enums';

@Component({
    selector: 'app-page-header',
    imports: [FontAwesomeModule],
    templateUrl: './page-header.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './page-header.component.css'
})
export class PageHeaderComponent implements OnInit {
  @Input() title_input: string = '';
  @Input() icon_input: string = 'spinner';
  @Input() privileges_input: number = 0;
  @Input() section_input: string = '';
  @Input() component_input: string = '';

  public title_string: string = '';
  public icon_string: string = 'spinner';
  public privileges_string: string = '';
  static_environment = environment.STATIC;
  static_title_string = $localize`Demo version with static content`;

  // Shortcut maps for different sections
  private readonly schedule_shortcuts = schedule_shortcuts;
  private readonly runsheet_shortcuts = runsheet_shortcuts;
  private readonly facilities_shortcuts = facilities_shortcuts;
  private readonly profiles_shortcuts = profiles_shortcuts;
  private readonly global_shortcuts = global_shortcuts;
  private readonly other_shortcuts = other_shortcuts;

  // Selected shortcuts will be assigned based on the section
  private selected_shortcuts: any | null = null;

  constructor(private library: FaIconLibrary) {
    library.addIconPacks(fas);
  }

  ngOnInit(): void {
    this.selected_shortcuts = this.getShortcutsForSection(this.section_input);

    if (this.selected_shortcuts && this.component_input.length) {
      this.icon_string = this.selected_shortcuts[this.component_input][1];
      this.title_string = this.selected_shortcuts[this.component_input][2];
    }

    this.privileges_string = this.getPrivilegeString(this.privileges_input);
  }

  // Method to get shortcuts based on section
  private getShortcutsForSection(section: string): any | null {
    const shortcutMap: { [key: string]: any } = {
      'schedules': this.schedule_shortcuts,
      'experiments': this.runsheet_shortcuts,
      'resources': this.facilities_shortcuts,
      'profiles': this.profiles_shortcuts,
      'global': this.global_shortcuts,
      'other': this.other_shortcuts
    };

    return shortcutMap[section] || null;
  }

  // Method to get privilege string based on input
  private getPrivilegeString(input: number): string {
    switch (input) {
      case 2:
        return privileges.admin;
      case 1:
        return privileges.staff;
      default:
        return '';
    }
  }
}
