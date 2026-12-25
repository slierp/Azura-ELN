import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';

/**
 * Empty state for list screens (prompt 06 F): icon + message + primary
 * action, shown when an API returns `[]` instead of a blank page. The action
 * is projected content (typically an `.az-btn-primary`), so pages keep their
 * own labels/links; wiring the component into every list screen is prompt 07.
 */
@Component({
  selector: 'app-empty-state',
  imports: [FontAwesomeModule],
  templateUrl: './empty-state.component.html',
  styleUrl: './empty-state.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EmptyStateComponent {
  /** FontAwesome solid icon name. */
  readonly icon = input<string>('inbox');
  /** Localised explanation of why the list is empty. */
  readonly message = input<string>('');
}