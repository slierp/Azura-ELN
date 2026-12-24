import { Component, Input, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { environment } from '../../app.environment';
import { NavService } from '../../core/nav.service';
// Privilege labels (numeric privilege level → message)
import { privileges } from '../../app.enums';

@Component({
    selector: 'app-page-header',
    imports: [FontAwesomeModule],
    templateUrl: './page-header.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './page-header.component.css'
})
export class PageHeaderComponent implements OnInit {
  constructor(
    private nav: NavService,
  ) { }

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

  ngOnInit(): void {
    // The nav model (core/nav.service.ts) is the single source for section
    // icons/titles; this component used to carry a third copy of the
    // section→shortcut mapping (page-header shortcutMap).
    const item = this.nav.lookup(this.section_input, this.component_input);
    if (item) {
      this.icon_string = item.icon;
      this.title_string = item.label;
    }

    this.privileges_string = this.getPrivilegeString(this.privileges_input);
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
